"""Descriptive calculator check on a closed functional run, never H1/H2 evidence."""
import argparse
import hashlib
import json
from pathlib import Path

from analysis.cohorts import summarize_cohort
from scripts.artifact_retention import inventory,index_bytes
from scripts.build_provenance import save_document
from scripts.validate_contracts import require
from scripts.verify_run import verify_run,bounded_rows
from tests.observed_run_check import classify_generator


def check(root,output):
    root=Path(root).absolute();output=Path(output).absolute()
    require(not output.exists() and not output.resolve().is_relative_to(root.resolve()),'cohort output must be fresh and outside raw')
    before=inventory(root)
    report=verify_run(root)
    require(report['receipt_status']=='completed' and all(report['gates'][key]['status']=='pass' for key in
        ('integrity','execution','configuration','events')),'functional run lacks closed validated client stream')
    classification=classify_generator(report)
    result=None
    if classification=='observed_consistent':
        resolution=json.loads((root/'resolution.json').read_bytes())
        start=resolution['measurement_start_offset_ms']*1000000;end=resolution['measurement_end_offset_ms']*1000000
        rows=list(bounded_rows(root/'client-events.jsonl'))
        # Only after the closed global generator A=C audit can terminal send times
        # determine this descriptive subcohort. No independent clock accuracy claim.
        sent=sum(start<=row['send_offset_ns']<end for row in rows)
        result=summarize_cohort(iter(rows),expected_run_id=report['run_id'],start_ns=start,end_ns=end,sent_count=sent)
        require(result['counts']['terminal']==report['observations']['measurement_client_cohort']['terminal_count'],
                'verifier/calculator measurement cohort differs')
    require(inventory(root)==before,'raw changed during cohort check')
    saved=dict(kind='functional_cohort_check',research_results=False,h1_eligible=False,h2_eligible=False,
        status='calculated' if result is not None else classification,
        calculation_null_reason=None if result is not None else 'generator_quality_invalid',
        generator_gate=report['gates']['generator'],generator_arrival_counts=report['observations']['arrival_counts'],
        count_basis='closed_global_generator_A_equals_C_and_send_offsets',
        input_inventory_sha256=hashlib.sha256(index_bytes(before)).hexdigest(),calculation=result)
    save_document(output,saved)
    print(json.dumps(dict(run_id=report['run_id'],status=saved['status'],
        counts=None if result is None else result['counts'],research_results=False),sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.input,args.output)
