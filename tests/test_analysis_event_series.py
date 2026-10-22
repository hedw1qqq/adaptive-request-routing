"""Known event arithmetic and snapshot guards, never measured routing performance."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.event_series import event_series,target_integral
from analysis.run_inputs import analyze_run,_AnalysisReader
from tests.test_analysis_cohorts import event,MS
from tests.test_verify_run import fixture,resign
from tests.primary_raw_fixture import primary_raw

NS=1000000000


def data(sends=(0,NS,2*NS),durations=None,outcomes=None):
    config=json.loads((Path(__file__).parent/'fixtures/contracts/config-valid.json').read_bytes())
    clients=[];routers=[];base=fixture()[1][0]
    for i,send in enumerate(sends):
        duration=10*MS if durations is None else durations[i];outcome='success' if outcomes is None else outcomes[i]
        c=event(i,send,duration,outcome=outcome,native=min(duration,9*MS));clients.append(c)
        routers.append(base|dict(request_id=c['request_id'],token_id=i,reserve_offset_ns=send+1,terminal_offset_ns=send+duration,
            outcome='success' if outcome=='success' else 'deadline'))
    load=dict(start_rate_rps=1,stages=[dict(duration_ms=10000,target_rate_rps=1)])
    return config,load,clients,routers


def calculate(config,load,clients,routers,traces=(),**options):
    return event_series(clients,routers,traces,**(dict(expected_run_id='synthetic_test_fixture',config=config,
        load=load,start_ns=0,end_ns=10*NS)|options))


class EventSeriesTests(unittest.TestCase):
    def test_exact_target_integral_hold_ramp_jump_and_partial(self):
        ramp=dict(start_rate_rps=2,stages=[dict(duration_ms=10000,target_rate_rps=6)])
        result=target_integral(ramp,2*NS,4*NS)
        self.assertEqual((result['numerator'],result['denominator']), (32,5));self.assertEqual(result['mean_rate_rps'],3.2)
        hold=dict(start_rate_rps=2,stages=[dict(duration_ms=0,target_rate_rps=4),dict(duration_ms=10000,target_rate_rps=4),
            dict(duration_ms=0,target_rate_rps=2),dict(duration_ms=5000,target_rate_rps=2)])
        result=target_integral(hold,8*NS,12*NS);self.assertEqual((result['numerator'],result['denominator']),(12,1))
        self.assertEqual(target_integral(hold,0,NS)['mean_rate_rps'],4)
        with self.assertRaises(ValueError): target_integral(ramp,0,11*NS)
        with self.assertRaises(ValueError): target_integral(ramp,False,NS)
        with self.assertRaises(ValueError): target_integral(dict(start_rate_rps=1,stages=(dict(duration_ms=0,target_rate_rps=1) for _ in range(2000))),0,1)

    def test_send_completion_drain_and_last_partial_bin(self):
        cfg,load,c,r=data((999*MS,NS,5900*MS,6*NS,8990*MS),(10*MS,10*MS,110*MS,10*MS,20*MS))
        result=calculate(cfg,load,c,r,start_ns=NS,end_ns=9*NS);bins=result['bins']
        self.assertEqual([b['sent'] for b in bins],[2,2]);self.assertEqual([b['success'] for b in bins],[2,2])
        self.assertFalse(bins[0]['partial_bin']);self.assertTrue(bins[1]['partial_bin'])
        self.assertEqual(bins[0]['p99_ns'],110*MS);self.assertEqual(bins[1]['p99_ns'],20*MS)
        self.assertEqual(bins[0]['completion_throughput_rps'],.4)
        self.assertAlmostEqual(bins[1]['completion_throughput_rps'],2/3)
        self.assertEqual(bins[0]['target']['numerator'],5)
        full=result['distributions'][0];self.assertEqual((full['sent'],full['success']), (4,4))
        self.assertEqual(full['histogram'],[[10*MS,2],[20*MS,1],[110*MS,1]])

    def test_exact_histogram_errors_all_errors_and_class_counts(self):
        cfg,load,c,r=data((0,NS,2*NS,3*NS),(10*MS,10*MS,110*MS,2500*MS),('success','success','success','deadline'))
        cfg['workload'].update(distribution='mixture',short_ms=5,long_ms=105,long_fraction=.05)
        c[2]['work_class']=c[3]['work_class']='long';result=calculate(cfg,load,c,r)
        all_rows,short,long=result['distributions']
        self.assertEqual(all_rows['histogram'],[[10*MS,2],[110*MS,1]])
        self.assertEqual((all_rows['success'],all_rows['error'],all_rows['slo_violations']),(3,1,2))
        self.assertEqual((short['sent'],long['sent'],long['error_fraction']),(2,2,.5))
        for client,router in zip(c,r): client.update(outcome='deadline',status=None,error_code='deadline',replica_id=None);router['outcome']='deadline'
        result=calculate(cfg,load,c,r);self.assertIsNone(result['distributions'][0]['histogram'])
        self.assertEqual(result['distributions'][0]['null_reason'],'empty_successes')
        self.assertEqual(result['distributions'][0]['error_fraction'],1)

    def test_distinct_bound_never_truncates_curve_or_quantiles(self):
        cfg,load,c,r=data(durations=(10*MS,11*MS,12*MS))
        with patch('analysis.event_series.DISTINCT',2): result=calculate(cfg,load,c,r)
        distribution=result['distributions'][0]
        self.assertEqual(distribution['success'],3);self.assertIsNone(distribution['histogram'])
        self.assertEqual(distribution['null_reason'],'distinct_duration_budget_exceeded')
        self.assertEqual(result['bins'][0]['p99_ns'],12*MS)

    def test_sparse_candidate_observation_is_not_idle_zero_and_missing_n_is_not_subset_mean(self):
        cfg,load,c,r=data((100*MS,NS,6*NS),(1500*MS,10*MS,10*MS))
        c[0]['replica_id']='replica-2';r[0]['replica_id']='replica-2'
        r[1]['age_active']=True
        def candidate(replica,n,age,score,hyp):
            return dict(replica_id=replica,n_before=n,oldest_age_ns=age,ewma_seconds=None,fast_seconds=.01,slow_seconds=.01,
                peak_seconds=None,score_seconds=score,hypothetical_score_seconds=hyp)
        trace=dict(schema_version=1,protocol_version=2,run_id='synthetic_test_fixture',request_id=c[1]['request_id'],
            candidates=[candidate('replica-1',0,0,.01,.01),candidate('replica-2',1,900*MS,.9,.02)],
            winner='replica-1',hypothetical_winner='replica-1',selected_reason='policy',observation_seed=cfg['observations']['seed'])
        before=deepcopy((c,r,trace));result=calculate(cfg,load,c,r,[trace])
        observed=next(x for x in result['replicas'] if x['start_ns']==0 and x['replica_id']=='replica-2')
        self.assertEqual(observed['candidate_oldest_age_mean_ns'],900*MS)
        idle=next(x for x in result['replicas'] if x['start_ns']==0 and x['replica_id']=='replica-1')
        self.assertEqual(idle['candidate_oldest_age_mean_ns'],0)
        self.assertEqual((idle['age_active_count'],idle['age_changes_winner_count']),(1,0))
        missing=next(x for x in result['replicas'] if x['start_ns']==5*NS and x['replica_id']=='replica-1')
        self.assertIsNone(missing['candidate_oldest_age_mean_ns']);self.assertEqual(missing['selected_n_before_mean'],0)
        self.assertEqual((c,r,trace),before)
        r[2].update(age_active=True,age_changes_winner=True)
        counted=calculate(cfg,load,c,r)
        self.assertEqual(sum(x['age_changes_winner_count'] for x in counted['replicas']),1)
        r[1]['n_before']=None;result=calculate(cfg,load,c,r)
        selected=next(x for x in result['replicas'] if x['start_ns']==0 and x['replica_id']=='replica-1')
        self.assertIsNone(selected['selected_n_before_mean']);self.assertEqual(selected['selected_n_before_null_reason'],'missing_selected_n_before')

    def test_aggregate_budgets_foreign_rows_and_noncanonical_window_rejected(self):
        cfg,load,c,r=data()
        with self.assertRaises(ValueError): calculate(cfg,load,c,r,max_events=5)
        c[-1]['run_id']='foreign'
        with self.assertRaises(ValueError): calculate(cfg,load,c,r,end_ns=NS)
        cfg,load,c,r=data();cfg['observations']['slo_ms']=200
        with self.assertRaises(ValueError): calculate(cfg,load,c,r)

    def test_reader_snapshot_unique_budget_and_late_schema_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);row=event(0,0,10*MS);raw=(json.dumps(row)+'\n').encode();(root/'rows').write_bytes(raw)
            reader=_AnalysisReader(root,{'rows':hashlib.sha256(raw).hexdigest()},1)
            first=reader.rows('rows');second=reader.rows('rows','client-event')
            self.assertIs(first,second);self.assertEqual(reader.events,1)
            row['send_offset_ns']=False;bad=(json.dumps(row)+'\n').encode();(root/'bad').write_bytes(bad)
            reader=_AnalysisReader(root,{'bad':hashlib.sha256(bad).hexdigest()},1);reader.rows('bad')
            with self.assertRaises(ValueError): reader.rows('bad','client-event')
            (root/'other').write_bytes(raw);reader=_AnalysisReader(root,{'rows':hashlib.sha256(raw).hexdigest(),'other':hashlib.sha256(raw).hexdigest()},1)
            reader.rows('rows')
            with self.assertRaises(ValueError): reader.rows('other')

    def test_fresh_raw_adapter_conditional_bands_supplementary_windows_and_cache_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a');result=analyze_run(root);series=result['event_series']
            self.assertEqual(series['status'],'calculated');self.assertEqual(len(series['bins']),60)
            self.assertEqual(sum(b['sent'] for b in series['bins']),300)
            self.assertEqual(sum(x['age_changes_winner_count'] for x in series['replicas']),0)
            self.assertEqual(len(series['boundaries']),2);self.assertEqual(len(series['supplemental_windows']),6)
            self.assertFalse(series['time_alignment_verified'])
            (root/'producer-binding.json').unlink();resign(root);result=analyze_run(root)
            self.assertEqual(result['event_series']['boundaries'],[])
            from analysis.event_series import analyze_event_series
            def change(*args,**kwargs):
                result=analyze_event_series(*args,**kwargs)
                with (root/'client-events.jsonl').open('ab') as stream: stream.write(b' ')
                resign(root)
                return result
            with patch('analysis.run_inputs.analyze_event_series',side_effect=change),self.assertRaisesRegex(ValueError,'raw changed during analysis'):
                analyze_run(root)


if __name__=='__main__': unittest.main()
