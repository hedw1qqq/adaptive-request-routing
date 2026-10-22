"""Actual committed compiler replay joined to synthetic raw; no runtime/scientific proof."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from unittest.mock import patch

from analysis.batches import analyze_batches,_summarize
from analysis.artifacts import publish_analysis,verify_analysis
from scripts.artifact_retention import inventory,sync_directory
from scripts.batch_verification import recorded_path
from scripts.build_provenance import save_document
from scripts.compiler_provenance import compiler_guard
from scripts.validate_contracts import require


def check(root,build_root,runner_root,output,*,repo=None,go='go'):
    root=Path(root).absolute();output=Path(output).absolute()
    for read_root in (root,Path(build_root).absolute(),Path(runner_root).absolute()):
        require(not output.resolve().is_relative_to(read_root.resolve()) and not read_root.resolve().is_relative_to(output.resolve()),
            'checker output overlaps raw/evidence')
    output.mkdir(mode=0o700,exist_ok=False)
    ledger=[json.loads(v) for v in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
    assigned=next(v['assignment'] for v in ledger if v['phase']=='assigned')
    mapping=str(recorded_path(assigned['directory']).parent.parent)
    before=inventory(root,verify_receipts=False)
    base=dict(repo=Path.cwd() if repo is None else Path(repo).absolute(),build_root=Path(build_root).absolute(),
        runner_root=Path(runner_root).absolute(),go=go)
    evidence=base|dict(output=output/'compiler')
    descriptor=dict(root=root,recorded_root=mapping,compiler_evidence=evidence)
    result=publish_analysis([descriptor],output/'artifact',resamples=40)
    require(verify_analysis(output/'artifact')['status']=='storage_only','publication storage check failed')
    proof=result['batches'][0]['audit']['compiler_reproduction_observation']
    require(result['provenance_gates']['compiler_reproduction']['status']=='pass' and proof['plan_jobs']==468 and
        proof['resolved_requests']==4,'actual compiler failed to reproduce primary raw identities')
    require(result['provenance_gates']['compiler_run_source_alignment']['status']=='unknown' and
        result['source_verified'] is False and result['pair_identity_verified'] is False and result['h2_eligible'] is False,
        'synthetic app source or scientific eligibility fabricated')
    require(result['comparisons']['H2']['available_n']==1 and result['comparisons']['H2']['variants'] is None,
        'compiler proof became nominal coverage')
    compiler_guard(evidence,proof)
    with patch('analysis.batches.verify_batch',side_effect=AssertionError('cached capture must fail at preflight')):
        try: analyze_batches([descriptor])
        except ValueError: pass
        else: raise ValueError('cached compiler output reused')
    bad_runner=output/'bad-runner';shutil.copytree(runner_root,bad_runner)
    runner=json.loads((bad_runner/'runner-build-provenance.json').read_bytes())
    with (bad_runner/runner['binary']).open('r+b') as stream:
        stream.seek(-1,2);last=stream.read(1);stream.seek(-1,2);stream.write(bytes([last[0]^1]))
    bad=base|dict(runner_root=bad_runner,output=output/'bad-compiler')
    rejected=analyze_batches([descriptor|dict(compiler_evidence=bad)],resamples=40)
    require(rejected['provenance_gates']['compiler_reproduction']['status']=='fail' and
        rejected['comparisons']['H2']['available_n']==0 and len(rejected['batches'][0]['audit']['runs'])==4,
        'known compiler failure did not block primary comparison or erased runs')
    require(not (Path(bad['output'])/'replay.stdout').exists(),'corrupted compiler reached replay')
    late=base|dict(output=output/'late-compiler');changed=False
    def mutate(*args,**kwargs):
        nonlocal changed
        value=_summarize(*args,**kwargs)
        if not changed:
            with (Path(late['output'])/'replay.stdout').open('ab') as stream: stream.write(b' ')
            changed=True
        return value
    with patch('analysis.batches._summarize',side_effect=mutate):
        try: analyze_batches([descriptor|dict(compiler_evidence=late)],resamples=40)
        except ValueError: pass
        else: raise ValueError('late compiler mutation survived analysis')
    require(changed,'negative fixture never reached a valid compiler capture')
    staged=base|dict(output=output/'staged-compiler');changed_after_stage=False
    def mutate_after_stage(path):
        nonlocal changed_after_stage
        sync_directory(path)
        if Path(path).name=='artifact':
            with (Path(staged['output'])/'replay.stdout').open('ab') as stream: stream.write(b' ')
            changed_after_stage=True
    with patch('analysis.artifacts.sync_directory',side_effect=mutate_after_stage):
        try: publish_analysis([descriptor|dict(compiler_evidence=staged)],output/'late-artifact',resamples=40)
        except ValueError: pass
        else: raise ValueError('compiler mutation after staging survived publication')
    require(changed_after_stage and not (output/'late-artifact').exists(),'late publication negative did not reach staged artifact')
    require(inventory(root,verify_receipts=False)==before,'source compiler analysis changed raw')
    compiler_guard(evidence,proof)
    save_document(output/'analysis.json',dict(fixture_kind='synthetic_test_fixture',**result))
    summary=dict(compiler_reproduction='pass',plan_jobs=proof['plan_jobs'],resolved_requests=proof['resolved_requests'],
        raw_unchanged=True,cached_capture='rejected_before_audit',corrupt_runner='blocked_with_all_run_reports',
        late_capture='rejected',after_staging_capture='rejected_without_publication',artifact_verification='storage_only',source_verified=False,
        research_results=False,analysis_sha256=hashlib.sha256((output/'analysis.json').read_bytes()).hexdigest())
    save_document(output/'summary.json',summary);print(json.dumps(summary,sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('input','build-root','runner-root','output'): parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--repo',type=Path,default=Path.cwd());parser.add_argument('--go',default='go')
    args=parser.parse_args();check(args.input,args.build_root,args.runner_root,args.output,repo=args.repo,go=args.go)
