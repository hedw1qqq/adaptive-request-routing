"""Independent audit of Go-emitted synthetic canonical repeat, not study data."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from scripts.batch_verification import verify_batch,audit_and_publish_batch,verify_index
from scripts.validate_contracts import require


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
    print('Go/Python canonical batch:6 retained synthetic runs,2 whole attempts,plan/assignment/raw join PASS; science false')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--recorded-root',help='explicit original absolute batch path when mapped across OSes')
    args=parser.parse_args();check(args.input,args.recorded_root)
