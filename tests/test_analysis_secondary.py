"""Known canonical calculation DTOs; never study data or source attestations."""
from copy import deepcopy
import json
import math
from pathlib import Path
import unittest

from analysis.secondary import calculate_secondary,_policy
from tests.test_analysis_contrasts import cohort

NS=1000000000


def member(block,algorithm,variant,scenario,series,*,alpha=None,rates=None,registered=False,n=10,late=0,errors=0):
    run=f'synthetic_{scenario}_{block}_{algorithm}_{variant}'+('' if alpha is None else '_'+str(alpha))
    config=json.loads((Path(__file__).parent/'fixtures/contracts/config-valid.json').read_bytes())
    width=360 if scenario=='E07' else 480 if scenario=='E08' else 300;start=90 if registered else 0
    config.update(scenario=scenario,algorithm=algorithm,variant=variant,policy=_policy(algorithm,variant))
    config['seeds']=dict(workload=block,routing=block+100000,fault=block+200000,order=block+300000)
    config['observations']['seed']=block+400000
    rate=1 if alpha is None else math.floor(alpha*2+.5)
    config['arrivals'].update(reference_capacity_rps=2,start_rate_rps=rate,stages=[dict(duration_s=width,rate_rps=rate,transition='hold')])
    load=dict(schema_version=1,protocol_version=2,run_id=run,endpoint='http://router:8080/v1/work',
        workload_seed=str(block),profile='delay',response_bytes=256,long_fraction=0,index_offset=0,start_rate_rps=1,
        stages=[dict(duration_ms=(start+width)*1000,target_rate_rps=rate)],preallocated_vus=1,max_vus=1,client_deadline_ms=2500,graceful_stop_ms=5000)
    cell='delay/'+scenario+('' if alpha is None else '/alpha-'+str(alpha))
    job=dict(plan_key=f'{cell}/{block}/{algorithm}/{variant}',cell_key=cell,series=series,profile='delay',scenario=scenario,e09_alpha=alpha,
        algorithm=algorithm,variant=variant,block=block,measurement_seconds=width,seeds=deepcopy(config['seeds']),order_stratum=cell+'|synthetic_matched',position=0)
    plan=dict(kind='protocol2_registered_plan' if registered else 'protocol2_budget_plan',preliminary=not registered,primary_blocks=n,
        warmup_seconds=start,drain_seconds=5,cooldown_seconds=30,schedule_order_seed=91001,order_algorithm='stratified-cyclic-PCG-FNV1a-v1',
        registration_sha256='b'*64 if registered else '',e09_rates=rates or [.8,1,1.2],
        e09_source=dict(path='synthetic-pilot.json',sha256='c'*64) if registered else None)
    raw=dict(schema_version=1,protocol_version=2,kind='protocol2_load_resolution',research_results=False,config=config,load_plan=load,
        measurement_start_offset_ms=start*1000,measurement_end_offset_ms=(start+width)*1000)
    canonical=deepcopy(raw)|dict(kind='protocol2_job_resolution',h2_eligible=False,job=job,plan=plan,template_config_sha256='a'*64,
        unverified_prerequisites=['synthetic_DTO_not_a_run'])
    m=cohort(run,n=10,late=late,errors=errors,width=width*NS)
    m['window'].update(start_ns=start*NS,end_ns=(start+width)*NS)
    calc=dict(status='descriptive_calculated',resolution=raw,measurement=m,input_inventory_sha256='d'*64,
        transitions=None,router_diagnostics=None,event_series=None)
    return run,calc,dict(binding=dict(status='pass'),canonical_job=canonical,retained=True,verification=None)


def batch(scenario='E07',algorithm='p2c_dae',variant='single',*,count=5,n=10,rates=None,registered=False):
    series={'single':'S4b','no_explore':'S4c','no_age':'S1','with_age':'S4a'}[variant]
    result=dict(batch_id='synthetic_secondary_DTO',audit=dict(runs={}),blocks=[],run_calculations={})
    for block in range(2001,2001+count):
        members=[]
        for v,s,late in ((variant,series,0),('default','S2' if scenario=='E08' else 'S1',1)):
            run,calc,bound=member(block,algorithm,v,scenario,s,n=n,late=late,rates=rates,registered=registered)
            result['run_calculations'][run]=calc;result['audit']['runs'][run]=bound;members.append(run)
        result['blocks'].append(dict(cell_key='delay/'+scenario,block_id=block,descriptive_attempt_selected=True,member_run_ids=members))
    return result


class SecondaryTests(unittest.TestCase):
    def test_complete_single_pair_known_effects_coverage_and_no_mutation(self):
        b=batch();before=deepcopy(b);result=calculate_secondary([b],resamples=40);self.assertEqual(b,before)
        group=next(g for g in result['ablations'] if g['contrast']=='dae_single')
        self.assertEqual(group['nominal_n'],5);self.assertEqual(group['missing_block_ids'],[])
        self.assertAlmostEqual(group['summary']['violation_difference']['point'],-.1)
        self.assertAlmostEqual(group['summary']['log_full_call_p99_ratio']['point'],1/11)
        self.assertEqual(group['summary']['log_goodput_ratio']['ci95'],dict(lower=1,upper=1))
        self.assertEqual(group['points'][0]['treatment_policy']['beta'],.5)
        self.assertIsNone(group['scientific_conclusion']);self.assertFalse(result['scientific_eligibility_verified'])
        self.assertNotIn('family_bounds',str(group['summary']))

    def test_all_registered_variants_and_reused_comparators(self):
        for scenario,algorithm,variant,count,contrast in [('E01','p2c_dae','no_age',10,'dae_no_age'),
            ('E05a','p2c_peak_ewma','with_age',10,'peak_with_age'),('E08','p2c_dae','single',5,'dae_single'),
            ('E07','p2c_dae','no_explore',5,'p2c_dae_no_explore'),('E07','p2c_peak_ewma','no_explore',5,'p2c_peak_ewma_no_explore')]:
            with self.subTest(variant=variant,algorithm=algorithm):
                b=batch(scenario,algorithm,variant,count=count);result=calculate_secondary([b],resamples=5)
                group=next(g for g in result['ablations'] if g['contrast']==contrast)
                self.assertIsNotNone(group['summary'],group['points']);self.assertEqual(group['nominal_n'],count)
                self.assertEqual(len(b['run_calculations']),2*count)

    def test_pair_metadata_negatives_and_no_partial_nominal_summary(self):
        for mutation in ('policy','template','plan','seed','load','series','phase','common','cell','run','unselected','missing'):
            b=batch();run=b['blocks'][0]['member_run_ids'][0];calc=b['run_calculations'][run];meta=b['audit']['runs'][run]['canonical_job']
            if mutation=='policy': calc['resolution']['config']['policy']['beta']=meta['config']['policy']['beta']=0
            elif mutation=='template': meta['template_config_sha256']='e'*64
            elif mutation=='plan': meta['plan']['schedule_order_seed']+=1
            elif mutation=='seed': calc['resolution']['config']['seeds']['routing']+=1;meta['config']['seeds']['routing']+=1
            elif mutation=='load': calc['resolution']['load_plan']['endpoint']=meta['load_plan']['endpoint']='http://other/v1/work'
            elif mutation=='series': meta['job']['series']='S1'
            elif mutation=='phase': calc['measurement']['window']['start_ns']=1
            elif mutation=='common': calc['resolution']['config']['deadlines']['router_ms']=meta['config']['deadlines']['router_ms']=1900
            elif mutation=='cell':
                b['blocks'][0]['cell_key']='delay/E08'
                control=b['blocks'][0]['member_run_ids'][1];b['audit']['runs'][control]['canonical_job']['job']['series']='S2'
            elif mutation=='run': calc['measurement']['run_id']='foreign'
            elif mutation=='unselected': b['blocks'][0]['descriptive_attempt_selected']=False
            else: b['blocks'][0]['member_run_ids'].remove(run)
            group=next(g for g in calculate_secondary([b],resamples=5)['ablations'] if g['contrast']=='dae_single' and
                g['cell_key']==('delay/E08' if mutation=='cell' else 'delay/E07'))
            with self.subTest(mutation=mutation):
                self.assertIsNone(group['summary']);self.assertIn(2001,group['missing_block_ids'])
                self.assertIsNone(group['points'][0]['effects'])
        group=next(g for g in calculate_secondary([batch(count=4)],resamples=5)['ablations'] if g['contrast']=='dae_single')
        self.assertEqual(group['missing_block_ids'],[2005]);self.assertEqual(group['summary_null_reason'],'incomplete_nominal_blocks')

    def test_all_errors_keep_counts_and_null_endpoint_without_deleting_block(self):
        b=batch()
        for calc in b['run_calculations'].values():
            if calc['resolution']['config']['variant']=='single':
                calc['measurement']=cohort(calc['measurement']['run_id'],n=10,errors=10,width=360*NS)
        g=next(g for g in calculate_secondary([b],resamples=5)['ablations'] if g['contrast']=='dae_single')
        self.assertIsNone(g['summary']['log_full_call_p99_ratio']['point']);self.assertEqual(len(g['points']),5)
        self.assertEqual(g['points'][0]['treatment_counts']['error'],10)
        self.assertAlmostEqual(g['summary']['error_difference']['point'],1)

    def test_saturation_registered_grid_and_rounded_measurement_rate_not_warmup(self):
        b=dict(batch_id='synthetic_saturation',audit=dict(runs={}),blocks=[],run_calculations={});rates=[.65,.85,1.05]
        for alpha in rates:
            run,calc,bound=member(2001,'p2c_dae','default','E09','S3',alpha=alpha,rates=rates,registered=True)
            b['run_calculations'][run]=calc;b['audit']['runs'][run]=bound
            b['blocks'].append(dict(cell_key=bound['canonical_job']['job']['cell_key'],block_id=2001,descriptive_attempt_selected=True,member_run_ids=[run]))
        result=calculate_secondary([b]);rows=result['saturation']
        self.assertEqual([r['intended_alpha'] for r in rows],rates)
        self.assertEqual([r['actual_measurement_rps'] for r in rows],[1,2,2]);self.assertEqual(rows[-1]['actual_measurement_over_Cref'],1)
        self.assertTrue(all(r['e09_rates']==rates and r['selected'] and not r['preliminary'] for r in rows))
        self.assertEqual(rows[-1]['e09_source']['sha256'],'c'*64);self.assertFalse(result['scientific_eligibility_verified'])
        bad=deepcopy(b);run=next(iter(bad['run_calculations']));bad['audit']['runs'][run]['canonical_job']['job']['e09_alpha']=.7
        self.assertEqual(calculate_secondary([bad])['saturation'][0]['status'],'unavailable')
        bad=deepcopy(b);run=next(iter(bad['run_calculations']));bad['run_calculations'][run]['resolution']['config']['arrivals']['stages'][0]['transition']='ramp'
        bad['audit']['runs'][run]['canonical_job']['config']['arrivals']['stages'][0]['transition']='ramp'
        self.assertFalse(calculate_secondary([bad])['saturation'][0]['selected'])

    def test_twenty_block_nominal_policy_is_preserved(self):
        g=next(g for g in calculate_secondary([batch('E01',variant='no_age',count=20,n=20)],resamples=5)['ablations'] if g['contrast']=='dae_no_age')
        self.assertEqual(g['nominal_n'],20);self.assertEqual(g['expected_block_ids'][-1],2020)
        self.assertIsNotNone(g['summary'])

    def test_saturation_batch_input_order_is_irrelevant(self):
        batches=[]
        for alpha in (.8,1,1.2):
            run,calc,bound=member(2001,'p2c_dae','default','E09','S3',alpha=alpha)
            cell=bound['canonical_job']['job']['cell_key']
            batches.append(dict(batch_id=cell,audit=dict(runs={run:bound}),run_calculations={run:calc},
                blocks=[dict(cell_key=cell,block_id=2001,descriptive_attempt_selected=True,member_run_ids=[run])]))
        self.assertEqual(calculate_secondary(batches,resamples=5),calculate_secondary(list(reversed(batches)),resamples=5))

    def test_no_mix_across_plans_or_attempts_and_no_extra_first_five_blocks(self):
        b=batch(count=6);g=next(g for g in calculate_secondary([b],resamples=5)['ablations'] if g['contrast']=='dae_single')
        self.assertEqual([p['block_id'] for p in g['points']],list(range(2001,2006)))
        b=batch();last=b['blocks'][-1]
        for run in last['member_run_ids']: b['audit']['runs'][run]['canonical_job']['plan']['primary_blocks']=20
        g=next(g for g in calculate_secondary([b],resamples=5)['ablations'] if g['contrast']=='dae_single')
        self.assertEqual(g['summary_null_reason'],'batch_structure_invalid')
        with self.assertRaisesRegex(ValueError,'duplicate'): calculate_secondary([batch(),batch()])
        with self.assertRaises(ValueError): calculate_secondary([],resamples=False)


if __name__=='__main__': unittest.main()
