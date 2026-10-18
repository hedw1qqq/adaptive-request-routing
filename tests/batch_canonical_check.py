"""Independent audit of Go-emitted synthetic canonical repeat, not study data."""
import argparse
import hashlib
import json
from pathlib import Path,PurePosixPath,PureWindowsPath
import shutil
import tempfile
from unittest.mock import patch
from scripts.batch_verification import verify_batch,audit_and_publish_batch,verify_index
from scripts.validate_contracts import require
from scripts.prepared_inputs import inspect_prepared_inputs
from scripts.canonical_manifest import seal_batch_run,verify_envelope
from scripts.registration_evidence import audit_registration_references


def check(root,recorded_root=None):
    report=verify_batch(root/'canonical-repeat',canonical_plan=root/'plan.json',recorded_root=recorded_root)
    for name in ('integrity','schedule','ledger','run_binding','canonical_plan_binding'):
        require(report['gates'][name]['status']=='pass','Go/Python canonical batch '+name+' mismatch')
    require([a['state'] for a in report['attempts']]==['external_invalid','observed'],'whole attempt repeat missing')
    require(len(report['runs'])==6 and all(r['canonical_job'] is not None for r in report['runs'].values()),'canonical identity missing')
    require(report['gates']['run_quality']['status']=='fail','synthetic missing client/raw must not pass')
    require(report['gates']['plan_provenance']['status']=='unknown' and not report['research_results'],'synthetic plan cannot attest science')
    with tempfile.TemporaryDirectory(prefix='arr-canonical-index-') as temporary:
        target=Path(temporary)/'index'
        audit_and_publish_batch(root/'canonical-repeat',target,canonical_plan=root/'plan.json',recorded_root=recorded_root)
        require(verify_index(target)['scope']=='storage_integrity_only','canonical index storage failed')
        require((target/'frozen-plan.json').read_bytes()==(root/'plan.json').read_bytes(),'exact frozen plan copy lost')
        bad=json.loads((root/'plan.json').read_bytes());bad['jobs'].pop()
        plan_path=Path(temporary)/'incomplete-plan.json';plan_path.write_text(json.dumps(bad),encoding='utf-8')
        invalid=verify_batch(root/'canonical-repeat',canonical_plan=plan_path,recorded_root=recorded_root)
        require(invalid['gates']['canonical_plan_binding']['status']=='fail' and len(invalid['runs'])==6,'bad plan erased runs or passed')
        checksum=hashlib.sha256((target/'frozen-plan.json').read_bytes()).hexdigest()
        require(checksum==report['frozen_plan_sha256'],'plan bytes/hash binding lost')
        # The external plan can change while staging is verified, even when
        # the changed bytes still decode to the same JSON object.
        late_plan=Path(temporary)/'late-plan.json';late_plan.write_bytes((root/'plan.json').read_bytes())
        late_target=Path(temporary)/'late-index'
        def changed_plan(stage):
            result=verify_index(stage)
            late_plan.write_bytes(late_plan.read_bytes()+b' ')
            return result
        with patch('scripts.batch_verification.verify_index',side_effect=changed_plan):
            try: audit_and_publish_batch(root/'canonical-repeat',late_target,canonical_plan=late_plan,recorded_root=recorded_root)
            except ValueError as error: require(str(error)=='frozen plan changed','unexpected late-plan failure')
            else: raise ValueError('late external plan mutation was published')
        require(not late_target.exists() and not list(Path(temporary).glob('.arr-batch-index-*')),'late-plan failure left published/staged index')
        captured=(root/'canonical-repeat/batch-inputs.json').exists()
        if captured:
            automatic=verify_batch(root/'canonical-repeat',recorded_root=recorded_root)
            require(automatic['gates']['canonical_plan_binding']['status']=='pass' and automatic['gates']['prepared_inputs']['status']=='pass','captured plan/template binding failed')
            auto_target=Path(temporary)/'captured-index'
            audit_and_publish_batch(root/'canonical-repeat',auto_target,recorded_root=recorded_root)
            require(verify_index(auto_target)['scope']=='storage_integrity_only','captured index storage failed')
            capture=json.loads((root/'canonical-repeat/batch-inputs.json').read_bytes())
            require((auto_target/'frozen-plan.json').read_bytes()==capture['plan_json'].encode('utf-8'),'captured plan reserialized')
        run,entry=next((run,entry) for run,entry in report['runs'].items() if entry['attempt']==2)
        seal=Path(temporary)/'canonical-run'
        state=seal_batch_run(root/'canonical-repeat',run,seal,canonical_plan=root/'plan.json',recorded_root=recorded_root)
        fields=json.loads((seal/'projection.json').read_bytes())['fields']
        require(fields['block_id']==entry['canonical_job']['job']['block'] and fields['series']==entry['canonical_job']['job']['series'],
                'fresh batch canonical job identity lost')
        require(state['status']=='unsealed' and verify_envelope(seal)['scope']=='storage_integrity_only','synthetic metadata became science')
        for name,status in [('registration-default','pass'),('registration-pilot','unknown')]:
            directory=root/name
            if directory.exists():
                captured=json.loads((directory/'batch-inputs.json').read_bytes())
                schedule=json.loads((directory/'batch-schedule.json').read_bytes())
                _,_,registration=inspect_prepared_inputs(captured,schedule)
                require(registration['status']==status,'registration metadata overclaimed or lost')
                references=directory/'references' if name=='registration-pilot' else None
                # Legacy exports predate references; new exports independently
                # check exactly the paths accepted by Go LoadRegistration.
                if references is None or references.exists():
                    integrity,observation=audit_registration_references(captured['registration'],references)
                    require(integrity['status']=='pass','Go/Python referenced registration integrity mismatch')
                    require(observation['scope']==('referenced_file_integrity_only' if references else 'no_external_references'),
                            'registration integrity scope overclaimed')
                batch=root/(name+'-batch')
                if batch.exists():
                    path_type=PurePosixPath if recorded_root is None or recorded_root.startswith('/') else PureWindowsPath
                    mapping=None if recorded_root is None else str(path_type(recorded_root).parent/(name+'-batch'))
                    registered=verify_batch(batch,recorded_root=mapping,registration_evidence_root=references)
                    require(all(registered['gates'][key]['status']=='pass' for key in ('integrity','schedule','ledger','canonical_plan_binding')),
                            'registered zero-dispatch batch structure/plan failed')
                    require(registered['receipt_status']=='aborted' and len(registered['runs'])==0,'zero-dispatch fixture fabricated runs')
                    require(registered['gates']['registration_reference_integrity']['status']=='pass','registered external refs not audited')
                    require(registered['gates']['plan_provenance']['status']=='unknown','file hashes became compiler proof')
                    registered_index=Path(temporary)/(name+'-index')
                    audit_and_publish_batch(batch,registered_index,recorded_root=mapping,registration_evidence_root=references)
                    require(verify_index(registered_index)['scope']=='storage_integrity_only','registered index storage failed')
                    if references is not None:
                        late=Path(temporary)/'late-registration-index'
                        late_references=Path(temporary)/'late-references';shutil.copytree(references,late_references)
                        def changed_reference(stage):
                            result=verify_index(stage)
                            (late_references/'raw.jsonl').write_bytes(b'changed synthetic fixture')
                            return result
                        with patch('scripts.batch_verification.verify_index',side_effect=changed_reference):
                            try: audit_and_publish_batch(batch,late,recorded_root=mapping,registration_evidence_root=late_references)
                            except ValueError: pass
                            else: raise ValueError('changed pilot reference was published')
                        require(not late.exists(),'changed reference published stale registration index')
    print('Go/Python canonical batch:6 retained synthetic runs,2 whole attempts,plan/assignment/raw join PASS; science false')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--recorded-root',help='explicit original absolute batch path when mapped across OSes')
    args=parser.parse_args();check(args.input,args.recorded_root)
