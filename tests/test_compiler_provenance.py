"""Mocked compiler contracts; actual committed-source checks are separate."""
from copy import deepcopy
import hashlib
import json
import os
import argparse
from contextlib import redirect_stderr
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.compiler_provenance import compare_replay,compiler_dependencies,capture_from_audit,compiler_guard,run_source_alignment,add_compiler_arguments,compiler_options
from scripts.build_provenance import prepare_snapshot,save_document
from scripts.artifact_retention import inventory,index_bytes
from tests.test_build_provenance import repository,git
from tests.test_batch_verification import fixture as batch_fixture
from tests.test_prepared_inputs import fixture as input_fixture


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(root):
    repo,_=repository(root)
    (repo/'toolchain.lock.json').write_text('{"go":"1.27.2"}\n',encoding='utf-8')
    git(repo,'add','toolchain.lock.json');git(repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','lock')
    commit=git(repo,'rev-parse','HEAD').decode().strip()
    build_root=root/'build';prepared=prepare_snapshot(repo,commit,build_root)
    build_names=('source.tar','snapshot-provenance.json','docker-version.json','build-intent.json','build.stdout','build.stderr','image.id','image-inspect.json')
    for name in build_names[2:]: (build_root/name).write_bytes(b'synthetic build payload')
    build=prepared|dict(status='built',requested_go_version='1.27.2',artifact_sha256={n:digest(build_root/n) for n in build_names})
    save_document(build_root/'build-provenance.json',build)
    tool=root/'synthetic-go';tool.write_bytes(b'synthetic compiler');tool.chmod(0o700)
    native=dict(GOOS='windows' if os.name=='nt' else 'linux',GOARCH='amd64',GOVERSION='go1.27.2',GOROOT=str(root))
    binary='experiment.exe' if os.name=='nt' else 'experiment'
    runner_root=root/'runner';runner_root.mkdir()
    settings={'-buildmode':'exe','-compiler':'gc','-trimpath':'true','CGO_ENABLED':'0','GOOS':native['GOOS'],'GOARCH':'amd64'}
    info=dict(GoVersion='go1.27.2',Path='github.com/hedw1qqq/adaptive-request-routing/cmd/experiment',Main=dict(Path='github.com/hedw1qqq/adaptive-request-routing'),Settings=[dict(Key=k,Value=v) for k,v in settings.items()])
    controls=dict(GOTOOLCHAIN='local',GOWORK='off',GOENV='off',GOFLAGS='',CGO_ENABLED='0')
    intent=dict(schema_version=1,protocol_version=2,research_results=False,commit=commit,
                source_inventory_sha256=build['source_inventory_sha256'],compiler_sha256=digest(tool),environment_controls=controls,
                argv=[str(tool),'build','-trimpath','-buildvcs=false','-o',str(runner_root/binary),'./cmd/experiment'])
    for name,value in [('compiler-observation.json',native),('compiler-selection.json',{}),('runner-build-intent.json',intent),('runner.buildinfo.json',info)]:
        save_document(runner_root/name,value)
    for name in ('runner-build.stdout','runner-build.stderr'): (runner_root/name).write_bytes(b'')
    (runner_root/binary).write_bytes(b'synthetic compiled binary')
    names=(binary,'compiler-observation.json','compiler-selection.json','runner-build-intent.json','runner-build.stdout','runner-build.stderr','runner.buildinfo.json')
    runner=dict(schema_version=1,protocol_version=2,kind='committed_runner_build_provenance',status='compiled',
                commit=commit,source_inventory_sha256=build['source_inventory_sha256'],build_provenance_sha256=digest(build_root/'build-provenance.json'),
                binary=binary,binary_sha256=digest(runner_root/binary),binary_bytes=(runner_root/binary).stat().st_size,
                requested_go_version='1.27.2',goos=native['GOOS'],goarch='amd64',compiler_sha256=digest(tool),buildinfo=info,
                compiler_verified=True,source_verified=False,runtime_verified=False,resource_verified=False,precision_verified=False,
                research_results=False,h1_eligible=False,h2_eligible=False,artifact_sha256={n:digest(runner_root/n) for n in names})
    save_document(runner_root/'runner-build-provenance.json',runner)
    evidence=dict(repo=repo,build_root=build_root,runner_root=runner_root,output=root/'capture',go=str(tool))
    return evidence,tool,native,info,runner


def replay_data():
    captured,_=input_fixture()
    request=dict(block_index=0,job_index=0,run_id='br_'+'1'*32)
    resolution=dict(synthetic_contract=True)
    report=dict(runs={request['run_id']:dict(**{k:request[k] for k in ('block_index','job_index')},canonical_job=resolution)})
    result=dict(schema_version=1,protocol_version=2,kind='protocol2_compiler_replay',source_verified=False,research_results=False,execution_authorized=False,
                plan=json.loads(captured['plan_json']),schedule=dict(synthetic_contract=True),resolutions=[dict(request=request,resolution=resolution)])
    return captured,report,result


def capture_fixture(root):
    from scripts.batch_verification import verify_batch
    evidence,tool,native,info,runner=dependencies(root)
    raw=root/'raw';batch_fixture(raw);report=verify_batch(raw)
    captured,_=input_fixture();plan=json.loads(captured['plan_json']);plan['jobs']=[];captured['plan_json']=json.dumps(plan)
    (raw/'batch-inputs.json').write_text(json.dumps(captured)+'\n',encoding='utf-8')
    for key in ('integrity','schedule','ledger','run_binding','canonical_plan_binding','prepared_inputs'):
        report['gates'][key]=dict(status='pass',reasons=[])
    report['input_inventory_sha256']=hashlib.sha256(index_bytes(inventory(raw,verify_receipts=False))).hexdigest()
    report['prepared_inputs_sha256']=digest(raw/'batch-inputs.json');report['schedule_sha256']=digest(raw/'batch-schedule.json')
    return raw,report,captured,evidence,tool,native,info,runner


class CompilerProvenanceTests(unittest.TestCase):
    def test_full_response_rejects_missing_changed_or_promoted_fields(self):
        captured,report,result=replay_data()
        compare_replay(result,captured,result['schedule'],report)
        for mutation in ('plan','schedule','missing','identity','resolution','source','extra'):
            value=deepcopy(result)
            if mutation=='plan': value['plan']['primary_blocks']=20
            elif mutation=='schedule': value['schedule']['other']=True
            elif mutation=='missing': value['resolutions']=[]
            elif mutation=='identity': value['resolutions'][0]['request']['run_id']='foreign'
            elif mutation=='resolution': value['resolutions'][0]['resolution']={}
            elif mutation=='source': value['source_verified']=True
            else: value['extra']=True
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): compare_replay(value,captured,result['schedule'],report)

    def test_source_and_payload_corruption_rejected_before_subprocess(self):
        for mutation in ('source','runner','proof','intent'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as tmp:
                evidence,tool,native,info,runner=dependencies(Path(tmp))
                if mutation=='source': (evidence['build_root']/'source/source.txt').write_bytes(b'changed')
                elif mutation=='runner': (evidence['runner_root']/runner['binary']).write_bytes(b'changed')
                elif mutation=='proof':
                    path=evidence['runner_root']/'runner-build-provenance.json';value=json.loads(path.read_bytes());value['commit']='f'*40;path.unlink();save_document(path,value)
                else:
                    path=evidence['runner_root']/'runner-build-intent.json';value=json.loads(path.read_bytes());value['environment_controls']['GOFLAGS']='-race';path.unlink();save_document(path,value)
                    proof=evidence['runner_root']/'runner-build-provenance.json';value=json.loads(proof.read_bytes());value['artifact_sha256'][path.name]=digest(path);proof.unlink();save_document(proof,value)
                with patch('scripts.compiler_provenance.bounded_command',side_effect=AssertionError('binary must not execute')):
                    with self.assertRaises(ValueError): compiler_dependencies(evidence)

    def test_dependency_fingerprint_uses_committed_source_and_pinned_compiler(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence,tool,native,info,runner=dependencies(Path(tmp))
            with patch('scripts.compiler_provenance.resolve_compiler',return_value=(str(tool),json.dumps(native).encode(),{})),patch('scripts.compiler_provenance.bounded_command',return_value=(json.dumps(info).encode(),b'')):
                result=compiler_dependencies(evidence)
            self.assertEqual(result['fingerprint']['commit'],runner['commit'])
            self.assertEqual(result['fingerprint']['runner_sha256'],runner['binary_sha256'])

    def test_legacy_without_capture_is_unknown_and_never_executes(self):
        from scripts.batch_verification import verify_batch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';batch_fixture(raw);report=verify_batch(raw)
            evidence,_,_,_,_=dependencies(root)
            with patch('scripts.compiler_provenance.bounded_command',side_effect=AssertionError('legacy must not execute')):
                state,observation=capture_from_audit(raw,report,evidence)
            self.assertEqual(state['status'],'unknown');self.assertFalse(observation['compiler_source_verified'])
            self.assertEqual(len(report['runs']),4)
            self.assertTrue((evidence['output']/'compiler-replay-provenance.json').is_file())
            evidence['output']=root/'integrated-capture'
            with patch('scripts.compiler_provenance.bounded_command',side_effect=AssertionError('legacy must not execute')):
                integrated=verify_batch(raw,compiler_evidence=evidence)
            self.assertEqual(integrated['gates']['compiler_reproduction']['status'],'unknown')
            self.assertEqual(len(integrated['runs']),4)

    def test_rebuild_replay_and_late_guard_reject_mutations(self):
        for mutation in ('none','rebuild','response','sdk','raw'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as tmp:
                raw,report,captured,evidence,tool,native,info,runner=capture_fixture(Path(tmp))
                replay_calls=[]
                def command(argv,**options):
                    stdout=b''
                    if argv[1]=='version': return json.dumps(info).encode(),b''
                    if argv[1]=='build':
                        Path(argv[argv.index('-o')+1]).write_bytes(b'wrong' if mutation=='rebuild' else b'synthetic compiled binary')
                    else:
                        self.assertEqual(Path(argv[0]).parent,evidence['output'])
                        replay_calls.append(argv)
                        requests=json.loads((evidence['output']/'requests.json').read_bytes())
                        result=dict(schema_version=1,protocol_version=2,kind='protocol2_compiler_replay',source_verified=False,
                            research_results=False,execution_authorized=False,plan=json.loads(captured['plan_json']),
                            schedule=json.loads((raw/'batch-schedule.json').read_bytes()),resolutions=[dict(request=r,resolution=report['runs'][r['run_id']]['canonical_job']) for r in requests])
                        if mutation=='response': result['resolutions'][0]['resolution']={'wrong':True}
                        if mutation=='sdk': tool.write_bytes(b'changed SDK')
                        if mutation=='raw': (raw/'changed-after-replay.txt').write_bytes(b'changed')
                        stdout=json.dumps(result).encode()
                    prefix=options.get('evidence_prefix')
                    if prefix is not None:
                        Path(str(prefix)+'.stdout').write_bytes(stdout);Path(str(prefix)+'.stderr').write_bytes(b'')
                    return stdout,b''
                with patch('scripts.compiler_provenance.resolve_compiler',return_value=(str(tool),json.dumps(native).encode(),{})),patch('scripts.compiler_provenance.bounded_command',side_effect=command):
                    state,observation=capture_from_audit(raw,report,evidence)
                    self.assertEqual(state['status'],'pass' if mutation=='none' else 'fail',state)
                    self.assertFalse(observation['research_results'])
                    if mutation=='rebuild': self.assertFalse(replay_calls)
                    if state['status']=='pass':
                        compiler_guard(evidence,observation)
                        (evidence['output']/'extra.txt').write_bytes(b'not declared')
                        with self.assertRaises(ValueError): compiler_guard(evidence,observation)
                        (evidence['output']/'extra.txt').unlink()
                        (evidence['output']/'replay.stdout').write_bytes(b'changed')
                        with self.assertRaises(ValueError): compiler_guard(evidence,observation)

    def test_runtime_source_alignment_never_fills_missing_source_commit(self):
        observation=dict(status='pass',compiler_fingerprint=dict(commit='a'*40))
        entry=dict(verification=dict(observations=dict(source_binding=dict(status='pass',source_verified=True,commit='a'*40))))
        report=dict(runs={'run':entry})
        self.assertEqual(run_source_alignment(report,observation)['status'],'pass')
        report['runs']['missing']={}
        self.assertEqual(run_source_alignment(report,observation)['status'],'unknown')
        entry['verification']['observations']['source_binding']['commit']='b'*40
        self.assertEqual(run_source_alignment(report,observation)['status'],'fail')

    def test_late_reference_failure_invalidates_compiler_and_keeps_runs(self):
        from scripts.batch_verification import verify_batch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';batch_fixture(raw)
            evidence,_,_,_,_=dependencies(root)
            observation=dict(status='pass',compiler_fingerprint=dict(commit='a'*40))
            with patch('scripts.registration_evidence.audit_registration_references',return_value=(dict(status='pass',reasons=[]),{})), \
                 patch('scripts.compiler_provenance.capture_from_audit',return_value=(dict(status='pass',reasons=[]),observation)), \
                 patch('scripts.compiler_provenance.compiler_guard_for_report'), \
                 patch('scripts.batch_verification.registration_guard_for_report',side_effect=ValueError('changed references')):
                report=verify_batch(raw,compiler_evidence=evidence)
            self.assertEqual(report['gates']['registration_reference_integrity']['status'],'fail')
            self.assertEqual(report['gates']['compiler_reproduction']['status'],'fail')
            self.assertEqual(report['gates']['plan_provenance']['status'],'fail')
            self.assertEqual(len(report['runs']),4)

    def test_compiler_cli_roots_are_explicit_and_all_or_none(self):
        parser=argparse.ArgumentParser();add_compiler_arguments(parser)
        self.assertIsNone(compiler_options(parser.parse_args([]),parser))
        for flags in (['--compiler-build-root','build'],['--compiler-go','foreign']):
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit): compiler_options(parser.parse_args(flags),parser)
        values=compiler_options(parser.parse_args(['--compiler-build-root','build','--compiler-runner-root','runner','--compiler-output','new']),parser)
        self.assertEqual(values['output'],Path('new'))


if __name__=='__main__': unittest.main()
