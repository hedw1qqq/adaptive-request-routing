"""Known artificial clock/age/health facts, not observed policy performance."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from analysis.router_diagnostics import router_diagnostics,analyze_router_diagnostics,_first,_up_stabilization,DiagnosticBudgetError
from analysis.run_inputs import analyze_run
from tests.test_analysis_transitions import records,IDS,MS,NS
from tests.primary_raw_fixture import primary_raw,rows,document
from tests.test_verify_run import resign


def data(variant='default'):
    config=json.loads((Path(__file__).parent/'fixtures/contracts/config-valid.json').read_bytes())
    config['variant']=variant;config['replicas']['endpoints']=[dict(id=i,url='http://'+i+':8080') for i in IDS]
    clients,routers=records(seconds=3,rate=2)
    for c,r in zip(clients,routers):
        # Router origin precedes client by20ms, and reservation occurs2ms after send.
        r.update(reserve_offset_ns=c['send_offset_ns']+22*MS,terminal_offset_ns=c['terminal_offset_ns']+20*MS)
    return config,clients,routers


def health(at,epoch,available,replica=IDS[0]):
    return dict(schema_version=1,protocol_version=2,event_type='health_transition',run_id='synthetic_test_fixture',
        replica_id=replica,offset_ns=at,epoch=epoch,available=available)


def calculate(config,clients,routers,health_rows=(),traces=(),**options):
    return router_diagnostics(clients,routers,health_rows,traces,**(dict(expected_run_id='synthetic_test_fixture',
        config=config,start_ns=0,end_ns=3*NS)|options))


class RouterDiagnosticTests(unittest.TestCase):
    def test_request_brackets_quantization_counts_and_first_not_from_sample(self):
        config,c,r=data();r[2].update(age_active=True,age_changes_winner=True);r[3]['age_active']=True
        before=deepcopy((config,c,r));result=calculate(config,c,r)
        clock=result['clock_translation']
        self.assertEqual((clock['client_minus_router_lower_ns'],clock['client_minus_router_upper_ns']),(-23*MS,-11*MS))
        self.assertEqual(clock['width_ns'],12*MS);self.assertFalse(clock['time_alignment_verified'])
        self.assertIsNone(clock['absolute_error_bound_ns'])
        self.assertEqual(clock['absolute_error_null_reason'],'independent_clock_accuracy_unverified')
        self.assertEqual(result['measurement_age_counts'],dict(client_attempts=6,reservations=6,age_active=2,age_changes_winner=1))
        self.assertEqual(result['all_run_first_age_change_router_offset_ns'],1022*MS)
        self.assertEqual(result['sampled_traces']['records'],0)
        first=result['events'][0]['age'];self.assertEqual(first['status'],'observed')
        self.assertEqual(first['delay_null_reason'],'conditional_interval_only')
        self.assertEqual(first['delay_interval_ns'],dict(lower=999*MS,upper=1011*MS))
        self.assertEqual((config,c,r),before)

    def test_no_age_semantics_zero_first_and_exploration_non_dae_negatives(self):
        config,c,r=data('no_age');r[0].update(age_active=True,age_changes_winner=True,reserve_offset_ns=0)
        result=calculate(config,c,r);self.assertEqual(result['all_run_first_age_change_router_offset_ns'],0)
        for mode in ('explore','other','inactive'):
            cfg,c,r=data();r[0].update(age_active=True,age_changes_winner=True)
            if mode=='explore': r[0]['selected_reason']='explore'
            elif mode=='other': cfg['algorithm']='p2c_peak_ewma'
            else: r[0]['age_active']=False
            reason='age changed without active term' if mode=='inactive' else 'age flag outside DAE pair policy'
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,reason): calculate(cfg,c,r)

    def test_single_variant_keeps_age_term_and_is_not_single_healthy_replica(self):
        config,c,r=data('single');config['policy']['tau_slow_ms']=config['policy']['tau_fast_ms']
        r[2].update(age_active=True,age_changes_winner=True)
        result=calculate(config,c,r)
        self.assertEqual(result['measurement_age_counts']['age_changes_winner'],1)
        self.assertEqual(result['all_run_first_age_change_router_offset_ns'],1022*MS)
        self.assertEqual(result['events'][0]['age']['status'],'observed')
        r[2].update(age_active=False,age_changes_winner=False);result=calculate(config,c,r)
        self.assertTrue(result['events'][0]['age']['right_censored'])
        self.assertEqual(result['all_run_first_age_change_null_reason'],'no_recorded_age_change')

    def test_single_variant_fresh_raw_retains_censoring_instead_of_not_applicable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a')
            resolution=json.loads((root/'resolution.json').read_bytes());config=resolution['config']
            config['variant']='single';config['policy']['tau_slow_ms']=config['policy']['tau_fast_ms']
            document(root,'resolution.json',resolution);document(root,'resolved-config.json',config);resign(root)
            result=analyze_run(root);diagnostic=result['router_diagnostics']
            self.assertEqual(result['status'],'descriptive_calculated');self.assertEqual(diagnostic['status'],'calculated')
            self.assertTrue(all(e['age']['status']=='right_censored' for e in diagnostic['calculation']['events']))
            self.assertEqual(result['event_series']['status'],'calculated')
            self.assertFalse(result['h1_eligible']);self.assertIsNone(result['scientific_conclusion'])

    def test_no_success_or_inconsistent_translation_never_uses_midpoint_or_utc(self):
        config,c,r=data()
        for row in c: row.update(outcome='deadline',status=None,error_code='deadline',replica_id=None)
        result=calculate(config,c,r)
        self.assertEqual(result['clock_translation']['null_reason'],'no_successful_request_brackets')
        self.assertIsNone(result['events'][0]['age'])
        config,c,r=data();r[-1]['reserve_offset_ns']+=100*MS;r[-1]['terminal_offset_ns']+=100*MS
        result=calculate(config,c,r)
        self.assertEqual(result['clock_translation']['null_reason'],'constant_offset_intersection_empty')
        self.assertIsNone(result['events'][0]['age'])

    def test_exact_first_boundary_ambiguity_censor_and_health_absence(self):
        def r(at): return dict(at_ns=at,identity=str(at))
        self.assertEqual(_first([r(0)],(0,0,100,100))['delay_interval_ns'],dict(lower=0,upper=0))
        for values in ([r(10),r(20)],[r(95)]):
            result=_first(values,(5,15,90,100));self.assertEqual(result['status'],'boundary_ambiguous');self.assertIsNone(result['delay_interval_ns'])
        result=_first([r(4),r(100)],(5,15,90,100))
        self.assertTrue(result['right_censored']);self.assertIsNone(result['delay_ns'])
        self.assertEqual(result['horizon_interval_ns'],dict(lower=75,upper=95))
        result=_first([],(5,15,90,100),health=True)
        self.assertEqual(result['status'],'not_observed');self.assertFalse(result['right_censored'])
        with self.assertRaises(ValueError): _first([],(0,20,10,30))

    def test_same_recorder_health_chain_out_of_file_order_and_control_projection(self):
        config,c,r=data();h=[health(2500*MS,2,True),health(100*MS,1,False)]
        # Replica a is DOWN during this phase; every receipt selects the healthy b.
        for client,router in zip(c,r): client['replica_id']=IDS[1];router['replica_id']=IDS[1]
        spec=dict(event_id='fault',targets=[IDS[0]],kind='synthetic_applied_control',start_lower_ns=50*MS,
            start_upper_ns=50*MS,end_lower_ns=3*NS,end_upper_ns=3*NS)
        result=calculate(config,c,r,h,boundaries=[spec]);rep=result['health'][IDS[0]]
        self.assertEqual(rep['recorded_down_up_intervals'][0]['recorded_down_up_duration_ns'],2400*MS)
        self.assertEqual(rep['transitions'][0]['epoch'],1)
        down=result['events'][1]['health'][IDS[0]]['down']
        self.assertEqual(down['delay_interval_ns'],dict(lower=27*MS,upper=39*MS))
        self.assertFalse(rep['transition_absence_proves_no_transition'])
        for bad in ([h[0]],h+[h[1]],[health(100,1,True)],[health(200,1,False),health(100,2,True)],
            [health(100,1,False,replica='foreign')]):
            with self.assertRaises(ValueError): calculate(config,c,r,bad)

    def test_trace_projection_sample_is_not_full_age_count(self):
        config,c,r=data();r[2].update(age_active=True,age_changes_winner=True);r[3].update(age_active=True,age_changes_winner=True)
        def candidate(replica):
            return dict(replica_id=replica,n_before=0,oldest_age_ns=0,ewma_seconds=None,fast_seconds=.01,slow_seconds=.01,
                peak_seconds=None,score_seconds=.01,hypothetical_score_seconds=.01)
        trace=dict(schema_version=1,protocol_version=2,run_id=c[2]['run_id'],request_id=c[2]['request_id'],
            candidates=[candidate(i) for i in IDS],winner=r[2]['replica_id'],hypothetical_winner=IDS[1],
            selected_reason='policy',observation_seed=config['observations']['seed'])
        result=calculate(config,c,r,traces=[trace])
        self.assertEqual(result['measurement_age_counts']['age_changes_winner'],2)
        self.assertEqual(result['sampled_traces']['age_changed_records'],1)
        self.assertIsNone(result['sampled_traces']['pair_denominator'])
        for bad in ([trace,trace],[trace|dict(observation_seed=0)],[trace|dict(request_id='foreign')]):
            with self.assertRaises(ValueError): calculate(config,c,r,traces=bad)

    def test_up_to_stabilization_keeps_negative_and_ambiguous_bounds(self):
        base=dict(clock_translation=dict(status='conditional',client_minus_router_lower_ns=-3,client_minus_router_upper_ns=-1),
            events=[dict(event_id='restore',health={'r':dict(up=dict(status='observed',first_router_offset_ns=10))})])
        for value,reason in ((6,'stabilization_before_recorded_up'),(8,'up_stabilization_order_ambiguous'),(10,None)):
            result=deepcopy(base);transitions=dict(events=[dict(event_id='restore',variants=dict(nominal=dict(status='observed',first_verified_start_ns=value)))])
            _up_stabilization(result,transitions)
            point=result['events'][0]['health']['r']['up_to_stabilization']['variants']['nominal']
            self.assertEqual(point['null_reason'],reason);self.assertIsNone(point['delay_ns'])
            self.assertEqual(point['conditional_interval_ns'],dict(lower=value-9,upper=value-7))

    def test_foreign_identity_units_and_aggregate_budgets_include_all_streams(self):
        config,c,r=data()
        with self.assertRaises(ValueError): calculate(config,c,r,max_events=len(c)+len(r)-1)
        with self.assertRaises(ValueError): calculate(config,c,r,[health(0,1,False)],max_events=len(c)+len(r))
        for mode in ('units','foreign','duplicate'):
            cfg,c,r=data()
            if mode=='units': r[0]['reserve_offset_ns']=False
            elif mode=='foreign': c[-1]['run_id']='foreign'
            else: r.append(r[0])
            with self.assertRaises(ValueError): calculate(cfg,c,r)

    def test_hash_bound_adapter_counts_semantic_invalid_and_missing_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a');result=analyze_run(root);diag=result['router_diagnostics']
            self.assertEqual(diag['status'],'calculated');self.assertEqual(len(diag['calculation']['events']),3)
            self.assertEqual(diag['calculation']['measurement_age_counts']['client_attempts'],300)
            (root/'producer-binding.json').unlink();resign(root);result=analyze_run(root)
            self.assertEqual(result['router_diagnostics']['applied_projection_null_reason'],'clock_binding_unavailable')
            self.assertEqual(len(result['router_diagnostics']['calculation']['events']),1)
            bad=[health(0,2,True,replica='replica-1')];rows(root,'health-events.jsonl',bad);resign(root)
            result=analyze_run(root)
            self.assertEqual(result['router_diagnostics']['status'],'invalid_diagnostics');self.assertIsNone(result['router_diagnostics']['calculation'])

    def test_adapter_read_hash_and_budget_errors_are_not_semantic_diagnostics(self):
        config,c,r=data();config['events']=[]
        class Reader:
            hashes={}
            def rows(self,name,schema):
                return r if name=='router.stdout' else [health(0,1,False)] if name=='health-events.jsonl' else []
        with self.assertRaises(DiagnosticBudgetError):
            analyze_router_diagnostics(Reader(),config,c,'synthetic_test_fixture',0,3*NS,None,max_events=len(c)+len(r))
        class Changed:
            def rows(self,*args): raise ValueError('synthetic hash mismatch')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            analyze_router_diagnostics(Changed(),config,c,'synthetic_test_fixture',0,3*NS,None,max_events=100)


if __name__=='__main__': unittest.main()
