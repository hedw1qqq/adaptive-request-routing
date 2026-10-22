"""Go resolver to closed synthetic raw and secondary tables; no workloads executed."""
import argparse
import json
from pathlib import Path

from analysis.secondary import calculate_secondary,G3
from analysis.run_inputs import analyze_run
from analysis.figure_data import extract_tables
from scripts.build_provenance import bounded_command,save_document
from scripts.validate_contracts import validate_document,require
from scripts.verify_run import parse_document
from tests.primary_raw_fixture import primary_raw
from tests.test_analysis_figures import report_fixture,write_artifact

ROOT=Path(__file__).resolve().parents[1]


def check(executable,output):
    output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False);executable=Path(executable).absolute()
    template=parse_document((ROOT/'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
    template['arrivals']['reference_capacity_rps']=2;save_document(output/'template.json',template)
    cases=[('E09',a,algorithm,variant) for a in ('.8','1','1.2') for algorithm,variant in sorted(G3)]
    for scenario,methods in [('E01',[('p2c_dae','default'),('p2c_dae','no_age')]),
        ('E07',[('p2c_dae',v) for v in ('default','no_age','single','no_explore')]+
            [('p2c_peak_ewma',v) for v in ('default','with_age','no_explore')]),
        ('E08',[('p2c_dae','default'),('p2c_dae','single')]),
        ('E05a',[('p2c_peak_ewma','default'),('p2c_peak_ewma','with_age')]),
        ('E11',[('p2c_peak_ewma','default'),('p2c_peak_ewma','with_age')])]:
        cases.extend((scenario,None,algorithm,variant) for algorithm,variant in methods)
    batch=dict(batch_id='synthetic_Go_secondary_join',audit=dict(runs={},attempts=[],
        gates=dict(schedule=dict(status='unknown',reasons=['controlled_join_not_executed_batch']))),blocks=[],run_calculations={})
    groups={}
    for i,(scenario,alpha,algorithm,variant) in enumerate(cases):
        # Go canonical keys print .8 as 0.8; no hand-written resolved policies.
        cell='delay/'+scenario+('' if alpha is None else '/alpha-'+str(float(alpha)).removesuffix('.0'))
        key=f'{cell}/2001/{algorithm}/{variant}'
        stdout,stderr=bounded_command([str(executable),'resolve-job','--config',str(output/'template.json'),
            '--plan-key',key,'--run-id','synthetic_secondary_'+str(i),'--endpoint','http://router:8080/v1/work'],
            timeout=30,max_stdout=2<<20,max_stderr=65536,evidence_prefix=output/('job-'+str(i)))
        require(not stderr,'resolver stderr');canonical=parse_document(stdout.decode('utf-8'));validate_document('job-resolution',canonical)
        raw=output/('raw-'+str(i));primary_raw(raw,resolution=canonical);calculation=analyze_run(raw)
        require(calculation['status']=='descriptive_calculated' and not calculation['research_results'],'closed synthetic raw unavailable')
        run=calculation['verification']['run_id'];batch['run_calculations'][run]=calculation
        # This is a controlled join equality assertion, not verify_batch/source evidence.
        batch['audit']['runs'][run]=dict(binding=dict(status='pass'),canonical_job=canonical,retained=True,verification=calculation['verification'])
        groups.setdefault(cell,[]).append(run)
    for i,(cell,runs) in enumerate(sorted(groups.items())):
        batch['blocks'].append(dict(cell_key=cell,block_id=2001,descriptive_attempt_selected=True,member_run_ids=runs))
        batch['audit']['attempts'].append(dict(attempt=1,block_index=i,state='observed',jobs=[dict(job_index=j,run_id=run,state='finished',verdict=None)
            for j,run in enumerate(runs)]))
    secondary=calculate_secondary([batch],resamples=40)
    require(len(secondary['saturation'])==9 and all(r['selected'] for r in secondary['saturation']),'Go saturation metadata unavailable')
    require({r['intended_alpha'] for r in secondary['saturation']}=={.8,1,1.2} and
        {r['actual_measurement_rps'] for r in secondary['saturation']}=={2},'rounded rates collapsed intended grid or used warmup rate')
    points=[p for g in secondary['ablations'] for p in g['points'] if p['status']=='calculated']
    require(len(points)==9 and all(g['summary'] is None for g in secondary['ablations']),'partial fixture manufactured aggregate or lost comparisons')
    require(all(p['effects']['log_full_call_p99_ratio']['value']==0 for p in points),'identical known latency fixtures changed ratio')
    report=report_fixture();report.update(comparisons={},batches=[batch],secondary=secondary,
        fixture_kind='Go_resolved_closed_synthetic_raw_join_not_executed_batch')
    tables=extract_tables(report);require(len(tables['tables']['V06'])==9,'figure tables lost declared grid')
    write_artifact(output/'analysis',report)
    save_document(output/'summary.json',dict(kind='synthetic_resolver_raw_join_check',research_results=False,source_verified=False,
        executed_workloads=0,resolved_jobs=len(cases),closed_synthetic_raw_runs=len(cases),saturation_points=9,paired_blocks=len(points),
        incomplete_nominal_summaries_unavailable=True,not_a_verify_batch_or_scientific_attestation=True))
    print(json.dumps(dict(resolved_jobs=len(cases),closed_synthetic_raw_runs=len(cases),saturation_points=9,paired_blocks=len(points),research_results=False),sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--experiment',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.experiment,args.output)
