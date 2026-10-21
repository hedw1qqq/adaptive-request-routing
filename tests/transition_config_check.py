"""Go scenarios to synthetic raw stabilization diagnostics; no workload execution."""
import argparse
import json
from pathlib import Path

from analysis.run_inputs import analyze_run
from scripts.build_provenance import bounded_command,save_document
from scripts.validate_contracts import require,validate_document
from scripts.verify_run import parse_document
from tests.primary_raw_fixture import primary_raw

ROOT=Path(__file__).resolve().parents[1]


def check(executable,output):
    output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False);executable=Path(executable).absolute()
    template=parse_document((ROOT/'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
    template['arrivals']['reference_capacity_rps']=2;save_document(output/'template.json',template)
    cases=[]
    for scenario in ('E03','E05a','E05b','E06b','E07','E11','E11b'):
        stdout,stderr=bounded_command([str(executable),'resolve-job','--config',str(output/'template.json'),
            '--plan-key',f'delay/{scenario}/2001/p2c_dae/default','--run-id','synthetic_transition_'+scenario,
            '--endpoint','http://router:8080/v1/work'],timeout=30,max_stdout=2<<20,max_stderr=65536,
            evidence_prefix=output/scenario)
        require(not stderr,'resolver stderr');resolution=parse_document(stdout.decode('utf-8'));validate_document('job-resolution',resolution)
        raw=output/('raw-'+scenario);primary_raw(raw,resolution=resolution);result=analyze_run(raw)
        require(result['status']=='descriptive_calculated' and result['transitions']['status']=='calculated','transition raw/config join failed')
        events=result['transitions']['events']
        require(len(events)==(1 if scenario in ('E03','E07') else 2),'wrong number of phase transitions')
        for event in events:
            require(set(event['variants'])==({'nominal'} if scenario=='E03' else {'nominal','conditional_left','conditional_right'}),'missing timing variants')
            require(all(v['status']=='unavailable' and v['adaptation_time_ns'] is None and v['null_reason'] in
                ('unstable_reference','reference_outside_phase') for v in event['variants'].values()),'sparse fixture manufactured adaptation')
        require(result['measurement']['counts']['sent']==(330 if scenario=='E03' else 360 if scenario=='E07' else 300),'wrong send cohort')
        save_document(output/(scenario+'-analysis.json'),dict(fixture_kind='synthetic_test_fixture',**result))
        cases.append(dict(scenario=scenario,transitions=len(events),measurement_sent=result['measurement']['counts']['sent']))
    save_document(output/'summary.json',dict(cases=cases,research_results=False,scope='synthetic_contract_check'))
    print(json.dumps(dict(scenarios=len(cases),transitions=sum(c['transitions'] for c in cases),
        sparse_adaptation_unavailable=True,research_results=False),sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.experiment,args.output)
