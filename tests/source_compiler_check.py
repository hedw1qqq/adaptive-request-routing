"""Actual source-bound compiler fixtures; no workload or scientific results."""
import argparse
import json
from pathlib import Path,PurePosixPath,PureWindowsPath
import shutil
from unittest.mock import patch

from scripts.artifact_retention import inventory,archive,restore,verify_archive
from scripts.batch_verification import audit_and_publish_batch,verify_index
from scripts.canonical_manifest import seal_batch_run,verify_envelope
from scripts.compiler_provenance import compiler_guard
from scripts.validate_contracts import require


def check(root,build_root,runner_root,output,*,repo=None,go='go',recorded_root=None):
    root=Path(root).absolute();output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False)
    base=dict(repo=Path.cwd() if repo is None else Path(repo).absolute(),build_root=Path(build_root).absolute(),
              runner_root=Path(runner_root).absolute(),go=go)
    summaries=[];canonical=None
    for name in ('canonical-repeat','registration-default-batch','registration-pilot-batch'):
        source=root/name;case=output/name;case.mkdir(mode=0o700)
        mapping=None
        if recorded_root is not None:
            path_type=PurePosixPath if recorded_root.startswith('/') else PureWindowsPath
            mapping=recorded_root if name=='canonical-repeat' else str(path_type(recorded_root).parent/name)
        references=root/'registration-pilot/references' if name=='registration-pilot-batch' else None
        before=inventory(source);evidence=base|dict(output=case/'compiler')
        options=dict(recorded_root=mapping,registration_evidence_root=references,compiler_evidence=evidence)
        report=audit_and_publish_batch(source,case/'index',**options)
        require(report['gates']['compiler_reproduction']['status']=='pass','actual source compiler did not reproduce '+name)
        require(report['gates']['compiler_run_source_alignment']['status']=='unknown','synthetic run source fabricated')
        expected='unknown' if name=='canonical-repeat' else 'pass'
        require(report['gates']['plan_provenance']['status']==expected,'compiler/registration provenance conflated with pilot validity: '+name)
        if name=='registration-pilot-batch':
            require(report['gates']['registration_inputs']['status']=='unknown','referenced hashes became pilot validity')
        require(all(report[key] is False for key in ('research_results','h1_eligible','h2_eligible','scientific_eligibility_verified')),
                'compiler promoted scientific eligibility')
        require(len(report['runs'])==(6 if name=='canonical-repeat' else 0),'source replay erased or invented runs')
        require(verify_index(case/'index')['scope']=='storage_integrity_only','index claimed source revalidation')
        observation=report['compiler_reproduction_observation'];compiler_guard(evidence,observation)
        require(inventory(source)==before,'actual compiler audit changed original raw')
        summary=dict(case=name,compiler='pass',plan_provenance=expected,run_source_alignment='unknown',
                     plan_jobs=observation['plan_jobs'],resolved_requests=observation['resolved_requests'],
                     response_sha256=observation['response_sha256'],proof_sha256=observation['proof_sha256'],
                     input_inventory_sha256=observation['input_inventory_sha256'],
                     compiler_fingerprint=observation['compiler_fingerprint'],research_results=False)
        summaries.append(summary);print(json.dumps(summary,sort_keys=True),flush=True)
        if name=='canonical-repeat': canonical=(source,case,mapping,before,report)

    source,case,mapping,before,report=canonical
    run,entry=next((run,entry) for run,entry in report['runs'].items() if entry['attempt']==2)
    state=seal_batch_run(source,run,case/'seal',recorded_root=mapping,compiler_evidence=base|dict(output=case/'seal-compiler'))
    projection=json.loads((case/'seal/projection.json').read_bytes())['fields']
    verification=json.loads((case/'seal/verification.json').read_bytes())
    require(state['status']=='unsealed' and verify_envelope(case/'seal')['scope']=='storage_integrity_only','compiler sealed synthetic run')
    require(projection['series']==entry['canonical_job']['job']['series'] and projection['block_id']==entry['canonical_job']['job']['block'],
            'fresh source-bound seal lost assigned identity')
    require(verification['gates']['batch_compiler_reproduction']['status']=='pass' and
            verification['gates']['batch_compiler_run_source_alignment']['status']=='unknown','seal compiler/runtime gate drift')

    # Storage verification is followed by a new source-bound compiler audit.
    archive(source,case/'retained.zip');restore(case/'retained.zip',case/'restored')
    require(verify_archive(case/'retained.zip')==before==inventory(case/'restored'),'compiler fixture retention differs')
    retained=audit_and_publish_batch(case/'restored',case/'retained-index',recorded_root=mapping or str(source),
        compiler_evidence=base|dict(output=case/'retained-compiler'))
    require(retained['gates']['compiler_reproduction']['status']=='pass' and len(retained['runs'])==6 and
            retained['compiler_reproduction_observation']['compiler_fingerprint']==report['compiler_reproduction_observation']['compiler_fingerprint'] and
            retained['compiler_reproduction_observation']['response_sha256']==report['compiler_reproduction_observation']['response_sha256'] and
            retained['compiler_reproduction_observation']['input_inventory_sha256']==report['compiler_reproduction_observation']['input_inventory_sha256'],
            'restored raw failed fresh source-bound reproduction')

    # Mutate isolated copies only. A corrupted original runner is never executed.
    copied=output/'bad-runner';shutil.copytree(base['runner_root'],copied)
    runner=json.loads((copied/'runner-build-provenance.json').read_bytes())
    binary=copied/runner['binary']
    with binary.open('r+b') as stream:
        stream.seek(-1,2);last=stream.read(1);stream.seek(-1,2);stream.write(bytes([last[0]^1]))
    invalid=audit_and_publish_batch(source,output/'bad-index',recorded_root=mapping,
        compiler_evidence=base|dict(runner_root=copied,output=output/'bad-compiler'))
    require(invalid['gates']['compiler_reproduction']['status']==invalid['gates']['plan_provenance']['status']=='fail' and
            len(invalid['runs'])==6,'bad runner passed or erased diagnostic runs')
    require(not (output/'bad-compiler/replay.stdout').exists(),'corrupted runner reached replay')
    require(verify_index(output/'bad-index')['scope']=='storage_integrity_only','failed diagnostic index cannot be retained')

    # Publication must recheck the newly captured response after staging.
    late=output/'late-compiler';destination=output/'late-index'
    def changed_capture(stage):
        result=verify_index(stage)
        with (late/'replay.stdout').open('ab') as stream: stream.write(b' ')
        return result
    with patch('scripts.batch_verification.verify_index',side_effect=changed_capture):
        try: audit_and_publish_batch(source,destination,recorded_root=mapping,compiler_evidence=base|dict(output=late))
        except ValueError: pass
        else: raise ValueError('late compiler mutation published an index')
    require(not destination.exists() and not list(output.glob('.arr-batch-index-*')),'late failure left publication/staging')

    # Reusing cached output cannot substitute for a fresh compiler capture.
    cached=audit_and_publish_batch(source,output/'cached-index',recorded_root=mapping,compiler_evidence=base|dict(output=case/'compiler'))
    require(cached['gates']['compiler_reproduction']['status']==cached['gates']['plan_provenance']['status']=='fail' and
            len(cached['runs'])==6,'cached output accepted or diagnostic runs lost')
    require(inventory(source)==before,'source-bound checks mutated raw')
    result=dict(cases=summaries,canonical_seal='unsealed',retained_source_reproduction='pass',corrupt_runner='rejected',late_capture_mutation='rejected',
                cached_capture='rejected',research_results=False,h1_eligible=False,h2_eligible=False)
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='cases'},sort_keys=True),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('input','build-root','runner-root','output'): parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--repo',type=Path,default=Path.cwd());parser.add_argument('--go',default='go');parser.add_argument('--recorded-root')
    args=parser.parse_args()
    check(args.input,args.build_root,args.runner_root,args.output,repo=args.repo,go=args.go,recorded_root=args.recorded_root)
