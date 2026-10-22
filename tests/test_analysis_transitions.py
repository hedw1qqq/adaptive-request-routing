"""Known artificial stabilization/censoring cases, never research outcomes."""
from copy import deepcopy
import unittest

from analysis.transitions import stabilization,_Series,WINDOW,_within
from tests.test_analysis_cohorts import event,MS
from tests.test_verify_run import fixture

NS=1000000000
IDS=('replica-1','replica-2')


def records(seconds=120,rate=20,duration=None,choose=None,errors=None):
    client=event(0,0,10*MS);router=fixture()[1][0];clients=[];routers=[]
    for i in range(seconds*rate):
        send=i*NS//rate;value=10*MS if duration is None else duration(send,i)
        replica=IDS[i%2] if choose is None else choose(send,i)
        failed=False if errors is None else errors(send,i)
        c=client|dict(request_id='r:'+str(i),work_index=i,send_offset_ns=send,terminal_offset_ns=send+value,
            duration_ns=value,full_call_duration_ns=value,replica_id=replica)
        if failed: c.update(outcome='deadline',status=None,error_code='deadline',replica_id=None)
        clients.append(c);routers.append(router|dict(request_id=c['request_id'],token_id=i,replica_id=replica))
    return clients,routers


def calculate(clients,routers,**options):
    params=dict(expected_run_id='synthetic_test_fixture',replica_ids=IDS,t0_ns=0,phase_end_ns=120*NS,
        reference_start_ns=60*NS,reference_end_ns=120*NS)
    return stabilization(clients,routers,**(params|options))


class TransitionTests(unittest.TestCase):
    def test_zero_adaptation_is_observed_but_reporting_is_retrospective(self):
        clients,routers=records();before=deepcopy((clients,routers));result=calculate(clients,routers)
        self.assertEqual((result['status'],result['adaptation_time_ns']),('observed',0))
        self.assertEqual(result['earliest_reporting_offset_ns'],30*NS)
        self.assertEqual(result['minimum_data_offset_ns'],120*NS)
        self.assertFalse(result['right_censored']);self.assertFalse(result['time_alignment_verified'])
        self.assertEqual(result['reference']['pooled']['success'],1200)
        self.assertEqual(result['peak_overshoot']['value_ns'],0)
        self.assertEqual(len(result['post_event_bins_5s']),24)
        self.assertEqual((clients,routers),before)

    def test_latency_tolerances_inclusive_with_absolute_floor(self):
        for baseline,upper in ((10*MS,11*MS),(MS,2*MS)):
            for extra in (0,1):
                clients,routers=records(duration=lambda send,i:upper+extra if send<10*NS else baseline)
                result=calculate(clients,routers)
                self.assertEqual(result['adaptation_time_ns'],(10 if extra else 0)*NS)

    def test_error_and_share_thresholds_use_exact_fractions(self):
        for failures,expected in ((2,0),(4,10)):
            clients,routers=records(errors=lambda send,i:send<10*NS and i<failures)
            result=calculate(clients,routers);self.assertEqual(result['adaptation_time_ns'],expected*NS)
        for count,expected in ((110,0),(111,10)):
            clients,routers=records(choose=lambda send,i:IDS[int(i>=count)] if send<10*NS else IDS[i%2])
            result=calculate(clients,routers);self.assertEqual(result['adaptation_time_ns'],expected*NS)

    def test_reference_share_vector_is_mean_of_bins_not_pooled_reservations(self):
        clients,routers=records()
        kept=[];routing=[]
        for c,r in zip(clients,routers):
            send=c['send_offset_ns']
            if send>=60*NS:
                bin_index=(send-60*NS)//WINDOW
                if bin_index%2==0 and c['work_index']%200>=100: continue
                replica=IDS[int(bin_index%2)]
                c=c|dict(replica_id=replica);r=r|dict(replica_id=replica)
            kept.append(c);routing.append(r)
        result=calculate(kept,routing)
        mean=result['reference']['mean_selection_shares'];pooled=result['reference']['pooled']['selection_shares']
        self.assertEqual(mean,dict(zip(IDS,(.5,.5))))
        self.assertAlmostEqual(pooled[IDS[0]],1/3)
        self.assertEqual(result['null_reason'],'unstable_reference')

    def test_unstable_sparse_empty_and_all_error_references_are_not_censored(self):
        cases=[records(rate=1),([],[]),records(errors=lambda s,i:True),
            records(duration=lambda send,i:20*MS if send>=60*NS and (send//WINDOW)%2 else 10*MS)]
        for clients,routers in cases:
            result=calculate(clients,routers)
            self.assertEqual(result['status'],'unavailable');self.assertEqual(result['null_reason'],'unstable_reference')
            self.assertIsNone(result['adaptation_time_ns']);self.assertFalse(result['right_censored'])
            self.assertIsNone(result['peak_overshoot']['value_ns'])
        sparse=calculate(*records(rate=1))
        self.assertIsNone(sparse['reference']['stable'])
        self.assertEqual(sparse['reference']['stability_null_reason'],'insufficient_reference_observations')

    def test_unknown_earlier_start_prevents_claiming_later_first_adaptation(self):
        clients,routers=records();pairs=[(c,r) for c,r in zip(clients,routers) if c['work_index']>=150]
        result=calculate([c for c,r in pairs],[r for c,r in pairs])
        self.assertEqual(result['null_reason'],'earlier_candidate_unresolved')
        self.assertEqual(result['first_verified_start_ns'],10*NS);self.assertIsNone(result['adaptation_time_ns'])
        # A definite error criterion failure rules out the early triple despite unknown p95.
        for i in range(2): pairs[i][0].update(outcome='deadline',status=None,error_code='deadline',replica_id=None)
        result=calculate([c for c,r in pairs],[r for c,r in pairs])
        self.assertEqual(result['adaptation_time_ns'],10*NS)

    def test_shifted_grid_can_be_genuinely_right_censored_with_stable_reference(self):
        def duration(send,index):
            if not 60*NS<=send<120*NS: return 110*MS
            k=(send-60*NS)//WINDOW;local=(index-1200)%200
            return 110*MS if (k%2==0 and local<10) or (k%2==1 and 100<=local<110) else 10*MS
        clients,routers=records(seconds=125,duration=duration)
        result=calculate(clients,routers,t0_ns=5*NS,phase_end_ns=125*NS)
        self.assertTrue(result['reference']['stable']);self.assertTrue(result['right_censored'])
        self.assertEqual(result['status'],'right_censored');self.assertIsNone(result['adaptation_time_ns'])
        self.assertEqual(result['horizon_ns'],90*NS)
        self.assertEqual(result['peak_overshoot']['value_ns'],100*MS)
        self.assertTrue(all(t['passed'] is False for t in result['candidate_triples']))

    def test_drain_completions_count_and_bad_equilibrium_is_still_visible(self):
        clients,routers=records(duration=lambda send,i:2000*MS if i==2399 else 110*MS)
        result=calculate(clients,routers)
        self.assertEqual(result['adaptation_time_ns'],0)
        self.assertEqual(result['reference']['pooled']['slo_violations'],1200)
        self.assertGreater(result['minimum_data_offset_ns'],120*NS)
        self.assertEqual(result['reference']['pooled']['p95_ns'],110*MS)

    def test_short_horizon_reference_phase_and_invalid_identity_units_budgets(self):
        clients,routers=records(seconds=60)
        result=calculate(clients,routers,phase_end_ns=29*NS)
        self.assertEqual(result['null_reason'],'insufficient_phase_horizon');self.assertIsNone(result['horizon_ns'])
        result=calculate(clients,routers,phase_end_ns=60*NS)
        self.assertEqual(result['null_reason'],'reference_outside_phase')
        with self.assertRaises(ValueError): calculate(clients,routers,replica_ids=('r'+str(i) for i in range(129)))
        with self.assertRaises(ValueError): calculate(clients,routers,phase_end_ns=650*NS)
        for mutation in ('client','router','token','join','foreign','units','limit'):
            c=deepcopy(clients);r=deepcopy(routers);options={}
            if mutation=='client': c.append(c[0])
            elif mutation=='router': r.append(r[0])
            elif mutation=='token': r[1]['token_id']=r[0]['token_id']
            elif mutation=='join': r.pop()
            elif mutation=='foreign': c[-1].update(run_id='foreign',send_offset_ns=500*NS,terminal_offset_ns=500*NS+c[-1]['duration_ns'])
            elif mutation=='units': c[0]['send_offset_ns']=False
            else: options['max_events']=1
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): calculate(c,r,**options)


if __name__=='__main__': unittest.main()
