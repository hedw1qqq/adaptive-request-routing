"""Cross-language pure compiler CLI fixtures, never committed-source proof."""
import argparse
import json
from pathlib import Path,PurePosixPath,PureWindowsPath
import tempfile

from scripts.artifact_retention import inventory
from scripts.batch_verification import verify_batch
from scripts.build_provenance import bounded_command
from scripts.validate_contracts import require
from scripts.verify_run import parse_document


def check(executable,root,output,recorded_root=None):
    executable=Path(executable).absolute();root=Path(root).absolute()
    output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False)
    summaries=[]
    for name in ('canonical-repeat','registration-default-batch','registration-pilot-batch'):
        source=root/name
        mapping=None
        if recorded_root is not None:
            path_type=PurePosixPath if recorded_root.startswith('/') else PureWindowsPath
            mapping=recorded_root if name=='canonical-repeat' else str(path_type(recorded_root).parent/name)
        report=verify_batch(source,recorded_root=mapping)
        require(all(report['gates'][key]['status']=='pass' for key in ('integrity','schedule','ledger','run_binding','canonical_plan_binding')),
                'compiler fixture batch join failed')
        before=inventory(source)
        captured=parse_document((source/'batch-inputs.json').read_text('utf-8'))
        schedule=parse_document((source/'batch-schedule.json').read_text('utf-8'))
        requests=[dict(block_index=entry['block_index'],job_index=entry['job_index'],run_id=run) for run,entry in report['runs'].items()]
        path=output/(name+'-requests.json');path.write_text(json.dumps(requests)+'\n',encoding='utf-8')
        args=[str(executable),'reproduce-batch','--inputs',str(source/'batch-inputs.json'),
              '--schedule',str(source/'batch-schedule.json'),'--requests',str(path)]
        if captured['registration'] is not None:
            registration=output/(name+'-registration.json')
            registration.write_bytes(captured['registration']['registration_json'].encode('utf-8'))
            args+=['--registration',str(registration)]
            if name=='registration-pilot-batch': args+=['--registration-evidence-root',str(root/'registration-pilot/references')]
        stdout,stderr=bounded_command(args,timeout=30,max_stdout=64<<20,max_stderr=65536,
                                      evidence_prefix=output/(name+'-compiler'))
        require(not stderr,'successful pure replay wrote unexpected stderr')
        result=parse_document(stdout.decode('utf-8'))
        require(result['schema_version']==1 and result['protocol_version']==2 and result['kind']=='protocol2_compiler_replay' and
                all(result[key] is False for key in ('source_verified','research_results','execution_authorized')),'compiler CLI overclaimed source/science')
        require(result['plan']==parse_document(captured['plan_json']) and result['schedule']==schedule,'compiler plan/schedule drift')
        require(len(result['resolutions'])==len(requests),'compiler dropped requests')
        for request,actual in zip(requests,result['resolutions']):
            require(actual['request']==request and actual['resolution']==report['runs'][request['run_id']]['canonical_job'],
                    'compiler full assigned resolution differs')
        require(inventory(source)==before,'pure compiler changed source batch')
        summary=dict(case=name,plan_jobs=len(result['plan']['jobs']),resolutions=len(requests),
                     response_bytes=len(stdout),source_verified=False,research_results=False)
        summaries.append(summary)
        print(json.dumps(summary,sort_keys=True))
    (output/'summary.json').write_text(json.dumps(summaries,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',required=True,type=Path);parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',type=Path);parser.add_argument('--recorded-root')
    args=parser.parse_args()
    if args.output is None:
        with tempfile.TemporaryDirectory(prefix='arr-compiler-replay-') as directory:
            check(args.experiment,args.input,Path(directory)/'outputs',args.recorded_root)
    else: check(args.experiment,args.input,args.output,args.recorded_root)
