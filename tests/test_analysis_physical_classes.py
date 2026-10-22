"""Known same-boot spans and send cohorts; not measured service performance."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from analysis.physical_classes import class_diagnostics
from analysis.run_inputs import analyze_run
from tests.test_analysis_event_series import data,NS,MS
from tests.test_verify_run import fixture,run_fixture
from tests.primary_raw_fixture import primary_raw


def records():
    config,_,clients,routers=data((0,NS,2*NS,3*NS),(10*MS,110*MS,2500*MS,2500*MS),('success','success','deadline','deadline'))
    config['scenario']='E11';config['workload'].update(distribution='mixture',short_ms=5,long_ms=105,long_fraction=.05)
    clients[1]['work_class']=clients[2]['work_class']='long';clients[1]['replica_id']='replica-2';routers[1]['replica_id']='replica-2'
    base=fixture()[2]['replica-1'];physical={}
    for i,endpoint in enumerate(config['replicas']['endpoints']):
        replica=endpoint['id'];boot=dict(base[0],replica_id=replica,boot_id=f'{i+1:032x}');rows=[]
        for c,r in zip(clients,routers):
            if r['replica_id']!=replica: continue
            admit=c['send_offset_ns']+(10 if i==0 else 100)*NS
            queue,service=(2*MS,5*MS) if c['work_index']==0 else (3*MS,105*MS) if c['work_index']==1 else (4*MS,40*MS)
            start=admit+queue;end=start+service;outcome='success' if c['outcome']=='success' else 'client_cancel'
            if c['work_index']==3: start=None;end=admit+100*MS;queue=service=None
            rows.append(dict(base[1],replica_id=replica,boot_id=boot['boot_id'],request_id=c['request_id'],
                terminal_sequence=len(rows)+1,admit_offset_ns=admit,start_offset_ns=start,end_offset_ns=end,
                queue_duration_ns=queue,service_duration_ns=service,captured_multiplier=None if start is None else 1,
                work_class=c['work_class'],outcome=outcome))
        end=max((r['end_offset_ns'] for r in rows),default=0)+1
        physical[replica]=[boot,*rows,dict(boot,phase='shutdown',offset_ns=end,terminal_count=len(rows))]
    return config,clients,routers,physical


def calculate(config,clients,routers,physical,**options):
    return class_diagnostics(clients,routers,physical,**(dict(config=config,run_id='synthetic_test_fixture',start_ns=0,end_ns=4*NS)|options))


class PhysicalClassTests(unittest.TestCase):
    def test_queue_quantiles_partial_error_service_shares_and_nominal_exposure(self):
        cfg,c,r,p=records();before=deepcopy((cfg,c,r,p));result=calculate(cfg,c,r,p)
        self.assertEqual((cfg,c,r,p),before);self.assertEqual(result['status'],'calculated')
        short,long=result['classes'];self.assertEqual(short['physical']['observed_not_started'],1)
        self.assertEqual(long['physical']['queue']['p50_ns'],3*MS);self.assertEqual(long['physical']['queue']['p99_ns'],4*MS)
        self.assertEqual(long['physical']['service_sum_ns'],145*MS);self.assertEqual(result['service_sum_ns'],150*MS)
        self.assertAlmostEqual(long['cohort_service_time_share'],29/30)
        self.assertEqual(long['client']['counts']['error'],1);self.assertEqual(short['client']['counts']['error'],1)
        self.assertEqual(long['client']['full_call_success']['p99_ns'],110*MS)
        exposure=result['nominal_requested_service_exposure'];self.assertEqual(exposure['target_fraction'],.05)
        self.assertEqual(exposure['observed_fraction'],.5);self.assertEqual(result['overall']['slo_violation_fraction'],.75)
        self.assertIsNone(result['time_window_occupancy']);self.assertFalse(result['time_alignment_verified'])
        cfg['workload'].update(short_ms=6,long_ms=86);self.assertEqual(calculate(cfg,c,r,p)['nominal_requested_service_exposure']['observed_fraction'],0)

    def test_cohort_boundary_drain_and_per_replica_denominators(self):
        cfg,c,r,p=records();result=calculate(cfg,c,r,p,start_ns=NS,end_ns=3*NS)
        self.assertEqual(result['overall']['sent'],2);self.assertEqual(result['service_sum_ns'],145*MS)
        self.assertEqual(result['classes'][1]['client']['counts']['terminal'],2)
        self.assertGreater(c[2]['terminal_offset_ns'],3*NS)
        local=[x for x in result['replicas'] if x['work_class']=='long']
        self.assertEqual(local[0]['cohort_service_time_share'],1);self.assertEqual(local[1]['cohort_service_time_share'],1)
        self.assertIsNone(local[2]['cohort_service_time_share']);self.assertEqual(local[2]['share_null_reason'],'zero_replica_service_time')

    def test_unaligned_origins_and_offsets_do_not_change_span_metrics(self):
        cfg,c,r,p=records();before=calculate(cfg,c,r,p)
        for i,rows in enumerate(p.values()):
            delta=(i+1)*1000*NS
            for row in rows:
                if row.get('kind')=='replica_lifecycle':
                    row['origin_utc']='2026-01-01T00:00:00Z'
                    if row['phase']=='shutdown': row['offset_ns']+=delta
                else:
                    for key in ('admit_offset_ns','start_offset_ns','end_offset_ns'):
                        if row[key] is not None: row[key]+=delta
        after=calculate(cfg,c,r,p);self.assertEqual(after,before)

    def test_missing_boot_tail_or_router_never_yields_complete_aggregate(self):
        cfg,c,r,p=records();p['replica-1'].pop();result=calculate(cfg,c,r,p)
        self.assertEqual(result['status'],'unavailable');self.assertIsNone(result['service_sum_ns'])
        self.assertEqual(result['overall']['sent'],4)
        self.assertTrue(all(x['cohort_service_time_share'] is None for x in result['classes']))
        self.assertIsNone(result['classes'][1]['physical']['queue']['p99_ns'])
        cfg,c,r,p=records();r.pop();result=calculate(cfg,c,r,p)
        self.assertEqual(result['status'],'invalid');self.assertIsNone(result['classes'][0]['attempted'])
        cfg,c,r,p=records();p['replica-1'][-1]['dropped']=1;result=calculate(cfg,c,r,p)
        self.assertEqual(result['status'],'invalid');self.assertIsNone(result['service_sum_ns'])

    def test_all_not_started_and_empty_samples_remain_null(self):
        cfg,c,r,p=records()
        for row in c: row.update(outcome='deadline',status=None,error_code='deadline',replica_id=None)
        for row in r: row['outcome']='deadline'
        for rows in p.values():
            for row in rows:
                if row.get('kind')!='replica_lifecycle': row.update(start_offset_ns=None,queue_duration_ns=None,service_duration_ns=None,captured_multiplier=None,outcome='client_cancel')
        result=calculate(cfg,c,r,p);self.assertEqual(result['status'],'calculated');self.assertEqual(result['service_sum_ns'],0)
        for group in result['classes']:
            self.assertIsNone(group['physical']['queue']['p99_ns']);self.assertEqual(group['share_null_reason'],'zero_total_service_time')
        empty=calculate(cfg,c,r,p,start_ns=5*NS,end_ns=6*NS)
        self.assertEqual(empty['overall']['sent'],0);self.assertIsNone(empty['overall']['error_fraction'])
        self.assertIsNone(empty['nominal_requested_service_exposure']['observed_fraction'])

    def test_foreign_class_boot_stage_identity_and_aggregate_budget(self):
        cfg,c,r,p=records();count=len(c)+len(r)+sum(map(len,p.values()))
        self.assertEqual(calculate(cfg,c,r,p,max_events=count)['records_checked'],count)
        with self.assertRaises(ValueError): calculate(cfg,c,r,p,max_events=count-1)
        for mode in ('class','boot','duration','foreign'):
            cfg,c,r,p=records()
            if mode=='class': p['replica-1'][1]['work_class']='long'
            elif mode=='boot': p['replica-1'][1]['boot_id']='f'*32
            elif mode=='duration': p['replica-1'][1]['queue_duration_ns']+=1
            else: c[-1]['run_id']='foreign'
            with self.subTest(mode=mode),self.assertRaises(ValueError): calculate(cfg,c,r,p,end_ns=NS)

    def test_fresh_raw_adapter_and_unrelated_scenarios(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed=Path(tmp)/'seed';run_fixture(seed);resolution=json.loads((seed/'resolution.json').read_bytes())
            cfg=resolution['config'];cfg.update(scenario='E11');cfg['workload'].update(distribution='mixture',short_ms=5,long_ms=105,long_fraction=.05)
            cfg['arrivals']['stages']=[dict(duration_s=300,rate_rps=1,transition='hold')]
            resolution['measurement_end_offset_ms']=300000;resolution['load_plan'].update(long_fraction=.05,stages=[dict(duration_ms=300000,target_rate_rps=1)])
            root=Path(tmp)/'raw';primary_raw(root,resolution=resolution);result=analyze_run(root)
            d=result['physical_classes'];self.assertEqual(d['status'],'calculated')
            self.assertEqual(d['overall']['sent'],300);self.assertEqual(d['service_sum_ns'],300)
            self.assertEqual(sum(x['client']['counts']['sent'] for x in d['classes']),300)
            self.assertFalse(result['research_results']);self.assertIsNone(result['scientific_conclusion'])
            other=Path(tmp)/'other';primary_raw(other);self.assertEqual(analyze_run(other)['physical_classes']['status'],'not_applicable')


if __name__=='__main__': unittest.main()
