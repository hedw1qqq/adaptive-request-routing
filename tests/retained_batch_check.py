"""Archive/restore/fresh audit of closed batches; storage is not scientific proof."""
import argparse
import hashlib
import json
from pathlib import Path

from scripts.artifact_retention import inventory,index_bytes,archive,restore,verify_archive
from scripts.batch_verification import verify_batch,audit_and_publish_batch,verify_index
from scripts.canonical_manifest import seal_batch_run,verify_envelope
from scripts.validate_contracts import require


def check(source,output,*,recorded_root=None,registration_evidence_root=None):
    source=Path(source).absolute();output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False)
    before=inventory(source)
    options=dict(recorded_root=recorded_root,registration_evidence_root=registration_evidence_root)
    original=verify_batch(source,**options)
    require(all(original['gates'][key]['status']=='pass' for key in ('integrity','schedule','ledger','run_binding')),
            'retention fixture input join invalid')
    bundle=output/'batch.zip';restored=output/'restored'
    require(archive(source,bundle)==before and verify_archive(bundle)==before and restore(bundle,restored)==before and
            inventory(restored)==before,'retained inventory changed')
    options['recorded_root']=str(source) if recorded_root is None else recorded_root
    report=audit_and_publish_batch(restored,output/'index',**options)
    require(report==original,'fresh restored audit differs from original audit')
    require(verify_index(output/'index')['scope']=='storage_integrity_only','restored index overclaimed')
    seals=[]
    for run,entry in report['runs'].items():
        if entry.get('receipt_sha256') is None: continue
        target=output/('seal-'+run)
        state=seal_batch_run(restored,run,target,**options)
        require(state['status']=='unsealed' and verify_envelope(target)['scope']=='storage_integrity_only','restored fixture became scientific seal')
        seals.append(run)
    require(inventory(source)==before and inventory(restored)==before,'fresh restore audit changed raw')
    summary=dict(kind='functional_retained_batch_check',research_results=False,h1_eligible=False,h2_eligible=False,
        receipt_status=report['receipt_status'],runs=len(report['runs']),attempts=len(report['attempts']),
        unsealed_envelopes=len(seals),files=len(before['files']),bytes=before['total_bytes'],
        inventory_sha256=hashlib.sha256(index_bytes(before)).hexdigest(),fresh_report_identical=True,
        external_dependencies_archived=False)
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--recorded-root');parser.add_argument('--registration-evidence-root',type=Path)
    args=parser.parse_args()
    check(args.input,args.output,recorded_root=args.recorded_root,registration_evidence_root=args.registration_evidence_root)
