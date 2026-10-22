"""Go scenarios to synthetic raw temporal diagnostics; no workload execution."""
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
    for scenario in ('E03','E05a','E05b','E06b','E07','E08','E11','E11b'):
        stdout,stderr=bounded_command([str(executable),'resolve-job','--config',str(output/'template.json'),
            '--plan-key',f'delay/{scenario}/2001/p2c_dae/default','--run-id','synthetic_transition_'+scenario,
            '--endpoint','http://router:8080/v1/work'],timeout=30,max_stdout=2<<20,max_stderr=65536,
            evidence_prefix=output/scenario)
        require(not stderr,'resolver stderr');resolution=parse_document(stdout.decode('utf-8'));validate_document('job-resolution',resolution)
        raw=output/('raw-'+scenario);primary_raw(raw,resolution=resolution);result=analyze_run(raw)
        series=result['event_series'];measurement=result['measurement']
        require(series['status']=='calculated' and sum(b['sent'] for b in series['bins'])==measurement['counts']['sent'] and
            series['distributions'][0]['success']==measurement['counts']['success'] and
            series['time_alignment_verified'] is False,'event-series cohort/uncertainty mismatch')
        require(len(series['bins'])==(96 if scenario=='E08' else 72 if scenario=='E07' else 60) and
            all(b['target']['mean_rate_rps']>0 for b in series['bins']),'wrong event-series grid/target integral')
        if scenario in ('E11','E11b'):
            physical=result['physical_classes']
            require(physical['status']=='calculated' and physical['overall']['sent']==measurement['counts']['sent'] and
                sum(c['client']['counts']['sent'] for c in physical['classes'])==measurement['counts']['sent'],
                'physical class cohort count mismatch')
            require(physical['nominal_requested_service_exposure']['target_fraction']==(.05 if scenario=='E11' else 0) and
                physical['time_window_occupancy'] is None,'nominal class exposure or clock semantics mismatch')
        diagnostic=result['router_diagnostics']
        require(diagnostic['status']=='calculated' and diagnostic['calculation']['clock_translation']['status']=='conditional',
            'router/client diagnostic join unavailable')
        require(diagnostic['calculation']['measurement_age_counts']['client_attempts']==result['measurement']['counts']['sent'] and
            diagnostic['calculation']['sampled_traces']['records']==0 and diagnostic['calculation']['time_alignment_verified'] is False,
            'router diagnostic counts/source assumptions mismatch')
        require(all(e['age']['status']=='right_censored' for e in diagnostic['calculation']['events']),
            'zero-age synthetic fixture manufactured first decision')
        if scenario=='E08':
            require(result['status']=='descriptive_calculated' and result['periodic']['status']=='calculated','periodic raw/config join failed')
            calculation=result['periodic']['calculation']
            require(len(calculation['bins'])==96 and len(calculation['plateaus'])==16 and len(calculation['cycles'])==8,
                'periodic windows omitted')
            require(calculation['lag']['lag_ns'] is None and all(p['peak_overshoot']['value_ns'] is None for p in calculation['plateaus']),
                'sparse periodic fixture manufactured lag/overshoot')
            require(calculation['selection_oscillation']['mean_l1']==0 and result['measurement']['counts']['sent']==720,
                'periodic counts/selection mismatch')
            require(result['transitions']['status']=='not_applicable','E08 manufactured adaptation')
            save_document(output/(scenario+'-analysis.json'),dict(fixture_kind='synthetic_test_fixture',**result))
            cases.append(dict(scenario=scenario,transitions=0,measurement_sent=720));continue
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
