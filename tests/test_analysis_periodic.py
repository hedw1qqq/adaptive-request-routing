"""Known artificial temporal signals; no measured research results."""
from copy import deepcopy
from fractions import Fraction
import unittest

from analysis.periodic import lag_from_bins,selection_oscillation,periodic,_better,NS,BIN
from analysis.periodic_inputs import analyze_periodic
from analysis.precision import MAX_SAFE_NS
from analysis.transitions import _peak_overshoot,_Series
from tests.test_analysis_transitions import records,IDS,MS


def calculate(clients,routers,**options):
    return periodic(clients,routers,**(dict(expected_run_id='synthetic_test_fixture',replica_ids=IDS,
        start_ns=0,end_ns=60*NS,target_rates_rps=[20]*6+[60]*6)|options))


class PeriodicTests(unittest.TestCase):
    def test_known_lag_direction_and_large_baseline(self):
        x=[2,8,1,9,3,7,6,4,10,5,11,4,8,3,12,7,2,13,5,1,9,6,14,3]
        for baseline in (0,MAX_SAFE_NS-1000000):
            y=[baseline+999,baseline+888]+[baseline+v for v in x[:-2]]
            result=lag_from_bins(x,y)
            self.assertEqual(result['lag_s'],10);self.assertEqual(result['curve'][2]['correlation'],1)
            self.assertEqual([p['n_pairs'] for p in result['curve']],list(range(24,17,-1)))
            self.assertFalse(result['research_results'])
        self.assertEqual(lag_from_bins(x,[v+100 for v in x])['lag_s'],0)
        clients,routers=records(seconds=120,duration=lambda s,i:(30 if s>=10*NS and ((s-10*NS)//(30*NS))%2 else 10)*MS)
        result=calculate(clients,routers,end_ns=120*NS,target_rates_rps=([20]*6+[60]*6)*2)
        self.assertEqual(result['lag']['lag_s'],10)
        self.assertEqual([p['peak_overshoot']['value_ns'] for p in result['plateaus']],[0,0,20*MS,0])

    def test_exact_ties_signed_maxima_and_invalid_or_constant_series(self):
        self.assertEqual(lag_from_bins(list(range(20)),list(range(20)))['lag_s'],0)
        self.assertEqual(lag_from_bins(list(range(20)),list(range(20,0,-1)))['lag_s'],0)
        for c,b,expected in (((1,4),(2,16),False),((-1,4),(-2,16),False),
            ((-1,9),(-1,4),True),((0,1),(-1,4),True),((1,9),(0,1),True)):
            self.assertEqual(_better(c,b),expected)
        self.assertTrue(_better((10**20-1,10**40),(10**20-2,10**40)))
        for x,y in (([],[]),([1],[2]),([1]*12,list(range(12))),(list(range(12)),[3]*12)):
            result=lag_from_bins(x,y);self.assertIsNone(result['lag_s']);self.assertTrue(result['null_reason'])
        for x,y in (([False],[1]),([1],[False]),([1],[1.5]),([1],[MAX_SAFE_NS+1]),([1,2],[1]),([1]*129,[1]*129)):
            with self.assertRaises(ValueError): lag_from_bins(x,y)

    def test_missing_bin_is_never_dropped_even_at_large_lags(self):
        y=list(range(20));y[0]=None;result=lag_from_bins(list(range(20)),y)
        self.assertIsNone(result['lag_s']);self.assertEqual(result['missing_bin_indices'],[0])
        self.assertTrue(all(p['correlation'] is None and p['null_reason']=='missing_response_bins' for p in result['curve']))

    def test_oscillation_exact_vectors_and_missing_pair_propagation(self):
        def b(a,c): return dict(reservations=a+c,selection_counts=dict(zip(IDS,(a,c))))
        bins=[b(1,2),b(2,1),b(1,0)]
        result=selection_oscillation(bins)
        self.assertEqual(result['mean_l1'],float(Fraction(2,3)))
        self.assertEqual([p['l1'] for p in result['pairs']],[float(Fraction(2,3))]*2)
        result=selection_oscillation([b(1,0),b(0,0),b(0,1),b(1,0)])
        self.assertIsNone(result['mean_l1']);self.assertEqual(result['pairs'][-1]['l1'],2)
        self.assertEqual(result['null_reason'],'missing_adjacent_vectors')
        for invalid in (b(-1,2),dict(reservations=2,selection_counts={'r':1}),b(True,0)):
            with self.assertRaises(ValueError): selection_oscillation([invalid])

    def test_config_adapter_rejects_noncanonical_before_reading_raw(self):
        config=dict(scenario='E08',observations=dict(slo_ms=100,window_s=5),events=[],
            arrivals=dict(stages=[dict(duration_s=30,rate_rps=1+i%2) for i in range(16)]))
        class NoRead:
            def rows(self,*args): raise OSError('synthetic reader failure')
        for mode in ('window','stage','rates','events','duration'):
            bad=deepcopy(config);end=480*NS
            if mode=='window': bad['observations']['window_s']=10
            elif mode=='stage': bad['arrivals']['stages'][3]['transition']='linear'
            elif mode=='rates': bad['arrivals']['stages'][3]['rate_rps']=3
            elif mode=='events': bad['events']=[{}]
            else: end-=NS
            result=analyze_periodic(NoRead(),bad,[],'synthetic_test_fixture',0,end,max_events=100)
            self.assertEqual(result['null_reason'],'periodic_config_not_canonical');self.assertIsNone(result['calculation'])
        config['replicas']=dict(endpoints=[dict(id=IDS[0])])
        with self.assertRaises(OSError): analyze_periodic(NoRead(),config,[],'synthetic_test_fixture',0,480*NS,max_events=100)
        result=analyze_periodic(NoRead(),dict(scenario='E01'),[],'synthetic_test_fixture',0,NS,max_events=100)
        self.assertEqual(result['status'],'not_applicable')

    def test_raw_bins_tail_p95_is_pooled_and_drain_is_retained(self):
        # Tail bin p95s 100ms and 10ms, pooled rank is not their 55ms mean.
        def duration(send,i):
            if 20*NS<=send<25*NS and i%100<10: return 100*MS
            return 10*MS
        clients,routers=records(seconds=60,duration=duration)
        clients[-1].update(duration_ns=2000*MS,full_call_duration_ns=2000*MS,terminal_offset_ns=clients[-1]['send_offset_ns']+2000*MS)
        before=deepcopy((clients,routers));result=calculate(clients,routers)
        self.assertEqual(len(result['bins']),12);self.assertEqual(len(result['plateaus']),2);self.assertEqual(len(result['cycles']),1)
        self.assertEqual([b['p95_ns'] for b in result['bins'][4:6]],[100*MS,10*MS])
        self.assertEqual(result['plateaus'][0]['reference']['p95_ns'],10*MS) # exactly 5% slow: nearest-rank p95 stays low
        self.assertEqual(result['plateaus'][0]['peak_overshoot']['value_ns'],90*MS)
        self.assertEqual(result['selection_oscillation']['mean_l1'],0)
        self.assertFalse(result['cycles_are_independent_repetitions']);self.assertFalse(result['source_verified'])
        self.assertGreater(result['minimum_data_offset_ns'],60*NS);self.assertEqual((clients,routers),before)
        # 11/200 > 5% raises pooled p95; arithmetic mean of per-bin p95 remains wrong.
        clients,routers=records(seconds=60,duration=lambda s,i:100*MS if 20*NS<=s<25*NS and i%100<11 else 10*MS)
        result=calculate(clients,routers)
        self.assertEqual(result['plateaus'][0]['reference']['p95_ns'],100*MS)
        self.assertEqual(result['plateaus'][0]['peak_overshoot']['value_ns'],0)

    def test_sparse_bin_qualifiers_and_foreign_rows_outside_window(self):
        clients,routers=records(seconds=60,rate=19);result=calculate(clients,routers)
        self.assertIsNone(result['lag']['lag_s'])
        self.assertTrue(all(b['p95_ns']==10*MS and b['lag_response_p95_ns'] is None for b in result['bins']))
        self.assertTrue(all(p['peak_overshoot']['value_ns'] is None for p in result['plateaus']))
        self.assertEqual(result['selection_oscillation']['mean_l1'],float(Fraction(2,95)))
        clients[-1].update(run_id='foreign',send_offset_ns=70*NS,terminal_offset_ns=70*NS+10*MS)
        with self.assertRaises(ValueError): calculate(clients,routers)
        with self.assertRaises(ValueError): calculate([],[],end_ns=61*NS)
        with self.assertRaises(ValueError): calculate([],[],target_rates_rps=[20]*12)
        with self.assertRaises(ValueError): calculate([],[],max_events=False)

    def test_post_event_tail_window_covers_unaligned_phase_end(self):
        clients,routers=records(seconds=120,duration=lambda s,i:110*MS if s>=116*NS else 10*MS)
        series=_Series(clients,routers,expected_run_id='synthetic_test_fixture',replica_ids=IDS,max_events=10000)
        bins=series.grid(2*MS,120*NS,BIN,end_aligned=True)
        self.assertEqual(len(bins),24);self.assertEqual((bins[-1]['start_ns'],bins[-1]['end_ns']),(115*NS,120*NS))
        self.assertEqual(bins[-1]['p95_ns'],110*MS)
        result=_peak_overshoot(bins,10*MS);self.assertEqual(result['value_ns'],100*MS)
        self.assertEqual(result['missing_bin_indices'],[])
        sparse=deepcopy(bins);sparse[0]['success']=99
        result=_peak_overshoot(sparse,10*MS);self.assertIsNone(result['value_ns'])
        self.assertEqual(result['missing_bin_indices'],[0])
        # Explicit signed difference is retained, not clamped to zero.
        self.assertEqual(_peak_overshoot([dict(success=100,p95_ns=10*MS)],20*MS)['value_ns'],-10*MS)
        with self.assertRaises(ValueError): series.grid(0,650*NS,BIN)


if __name__=='__main__': unittest.main()
