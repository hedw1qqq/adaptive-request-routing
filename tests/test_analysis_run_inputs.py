"""Fresh raw joins and conditional windows, never research evidence."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.run_inputs import analyze_run
from analysis.periodic_inputs import analyze_periodic
from analysis.cohorts import summarize_cohort
from scripts.artifact_retention import inventory
from scripts.verify_run import verify_run
from tests.primary_raw_fixture import primary_raw,document,rows
from tests.test_verify_run import resign


class RunInputTests(unittest.TestCase):
    def test_closed_raw_measurement_companions_and_unknown_science(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root);before=inventory(root)
            result=analyze_run(root)
            self.assertEqual(result['status'],'descriptive_calculated')
            self.assertEqual(result['measurement']['counts']['sent'],300)
            self.assertEqual(result['primary']['H2']['variants']['nominal']['counts']['sent'],300)
            self.assertEqual(result['connection_success']['blocked']['p99_ms'],.3)
            self.assertEqual(result['connection_success']['connecting']['p50_ms'],.2)
            self.assertEqual(result['measurement']['full_call_success']['p99_ns'],11000000)
            self.assertIn('precision',result['scientific_blockers'])
            self.assertIsNone(result['scientific_conclusion']);self.assertFalse(result['h2_eligible'])
            self.assertEqual(inventory(root),before)
            self.assertEqual(result['periodic']['status'],'not_applicable')

    def test_actual_ack_projection_and_all_sensitivities(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a');result=analyze_run(root)
            h1=result['primary']['H1'];h3=result['primary']['H3']
            self.assertEqual(h1['timing']['nominal_t0_ns'],60002000000)
            self.assertEqual(h1['timing']['conditional_left_t0_ns'],59998500000)
            self.assertEqual(h1['timing']['conditional_right_t0_ns'],60005500000)
            self.assertEqual(h1['timing']['projection_scope'],'conditional_projection_only')
            self.assertIsNone(h1['timing']['absolute_clock_error_bound_ns'])
            self.assertEqual(len(h1['variants']),6);self.assertEqual(len(h3['variants']),6)
            self.assertEqual(h1['variants']['nominal']['counts']['sent'],5)
            self.assertEqual(h1['variants']['conditional_left']['counts']['sent'],5)
            self.assertEqual(h1['variants']['conditional_left']['counts']['slo_violations'],0)
            self.assertEqual(h1['variants']['conditional_left_quantization']['counts']['slo_violations'],1)
            self.assertEqual(h3['variants']['nominal']['counts']['sent'],60)
            transitions=result['transitions'];self.assertEqual(transitions['status'],'calculated')
            degraded=transitions['events'][0]
            self.assertEqual(degraded['variants']['nominal']['t0_ns'],h1['timing']['nominal_t0_ns'])
            self.assertEqual(degraded['variants']['nominal']['null_reason'],'unstable_reference')
            self.assertEqual(degraded['variants']['conditional_left']['null_reason'],'reference_outside_phase')
            self.assertFalse(result['h1_eligible']);self.assertFalse(result['h3_eligible'])

    def test_no_age_is_comparator_for_quantization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a')
            resolution=json.loads((root/'resolution.json').read_bytes());config=resolution['config']
            config['variant']='no_age';config['policy']['beta']=0
            document(root,'resolved-config.json',config);document(root,'resolution.json',resolution);resign(root)
            result=analyze_run(root)
            cohort=result['primary']['H1']['variants']['conditional_left_quantization']
            self.assertEqual(cohort['sensitivity_role'],'comparator')
            self.assertEqual(cohort['counts']['slo_violations'],0)

    def test_missing_clock_allows_client_only_not_planned_fault_fallback(self):
        for scenario in ('E01','E05a'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';primary_raw(root,scenario)
                (root/'producer-binding.json').unlink();resign(root)
                result=analyze_run(root)
                self.assertEqual(result['status'],'descriptive_calculated')
                self.assertEqual(result['measurement']['counts']['sent'],300)
                if scenario=='E01': self.assertIsNotNone(result['primary']['H2']['variants'])
                else:
                    self.assertIsNone(result['primary']['H1']['variants'])
                    self.assertEqual(result['primary']['H1']['null_reason'],'clock_binding_unavailable')
                    self.assertEqual(result['transitions']['null_reason'],'clock_binding_unavailable')

    def test_contradictory_binding_invalidates_even_client_calculation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            binding=json.loads((root/'producer-binding.json').read_bytes());binding['conditional_lower_ns']+=1
            document(root,'producer-binding.json',binding);resign(root)
            result=analyze_run(root)
            self.assertEqual(result['status'],'quality_invalid');self.assertIsNone(result['measurement'])
            self.assertIn('clock_binding',result['calculation_blockers'])

    def test_missing_binding_does_not_hide_conflicting_saved_anchor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            (root/'producer-binding.json').unlink()
            anchor=json.loads((root/'producer-anchor.json').read_bytes());anchor['observed_unix_ms']+=1
            document(root,'producer-anchor.json',anchor);resign(root)
            result=analyze_run(root)
            self.assertEqual(result['status'],'quality_invalid');self.assertIsNone(result['measurement'])

    def test_drops_and_unknown_physical_tail_never_get_calculated(self):
        for mode,status in [('drops','quality_invalid'),('tail','quality_unavailable')]:
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';primary_raw(root)
                if mode=='drops':
                    summary=json.loads((root/'generator-summary.json').read_bytes());summary['dropped_iterations']=1
                    document(root,'generator-summary.json',summary)
                    path=root/'k6.stdout';lines=path.read_text('utf-8').splitlines()
                    lines[-1]='ARR_SUMMARY '+json.dumps(summary);path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
                else:
                    path=root/'replica-1.stdout';values=[json.loads(v) for v in path.read_text('utf-8').splitlines()]
                    rows(root,'replica-1.stdout',values[:-1])
                resign(root);result=analyze_run(root)
                self.assertEqual(result['status'],status);self.assertIsNone(result['measurement'])
                self.assertIsNone(result['primary'])
                self.assertIsNone(result['periodic'])

    def test_foreign_timeline_origin_disables_fault_windows_without_utc_subtraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a')
            values=[json.loads(v) for v in (root/'timeline.jsonl').read_text('utf-8').splitlines()]
            values[-2]['origin_utc']='2026-10-10T00:00:00Z';rows(root,'timeline.jsonl',values);resign(root)
            result=analyze_run(root)
            self.assertEqual(result['primary']['H1']['null_reason'],'fault_projection_invalid')
            self.assertIsNone(result['primary']['H1']['variants'])
            self.assertEqual(result['transitions']['null_reason'],'transition_projection_invalid')

    def test_missing_connection_timing_never_uses_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            clients=[json.loads(v) for v in (root/'client-events.jsonl').read_text('utf-8').splitlines()]
            clients[0]['timings']['blocked']=None;rows(root,'client-events.jsonl',clients)
            raw=(root/'k6.stdout').read_text('utf-8').splitlines()
            raw[1]='ARR_EVENT '+json.dumps(clients[0]);(root/'k6.stdout').write_text('\n'.join(raw)+'\n',encoding='utf-8')
            resign(root);result=analyze_run(root)
            timing=result['connection_success']['blocked']
            self.assertEqual((timing['observed'],timing['missing']),(299,1))
            self.assertIsNone(timing['p99_ms']);self.assertEqual(timing['null_reason'],'missing_success_timing')

    def test_missing_native_timing_disables_h2_without_hiding_full_call_companions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            clients=[json.loads(v) for v in (root/'client-events.jsonl').read_text('utf-8').splitlines()]
            clients[0].update(native_http_duration_ns=None,native_http_duration_ms=None,timing_null_reason='synthetic_missing')
            rows(root,'client-events.jsonl',clients)
            raw=(root/'k6.stdout').read_text('utf-8').splitlines();raw[1]='ARR_EVENT '+json.dumps(clients[0])
            (root/'k6.stdout').write_text('\n'.join(raw)+'\n',encoding='utf-8');resign(root)
            result=analyze_run(root)
            self.assertEqual(result['status'],'descriptive_calculated')
            self.assertEqual(result['measurement']['counts']['sent'],300)
            self.assertIsNone(result['measurement']['native_http_success']['p99_ns'])
            self.assertIsNone(result['primary']['H2']['variants'])
            self.assertEqual(result['primary']['H2']['null_reason'],'native_success_timing_incomplete')

    def test_late_mutation_and_aggregate_event_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            original=verify_run
            def mutate(*args,**kwargs):
                report=original(*args,**kwargs)
                (root/'policy-traces.jsonl').write_bytes(b'changed\n')
                return report
            with patch('analysis.run_inputs.verify_run',side_effect=mutate),self.assertRaises(ValueError): analyze_run(root)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            result=analyze_run(root,max_events=2)
            self.assertEqual(result['status'],'quality_invalid');self.assertIsNone(result['measurement'])

    def test_final_guard_after_calculation_and_no_phase_clamping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            def mutate(*args,**kwargs):
                result=summarize_cohort(*args,**kwargs)
                (root/'policy-traces.jsonl').write_bytes(b'changed\n')
                return result
            with patch('analysis.run_inputs.summarize_cohort',side_effect=mutate),self.assertRaises(ValueError): analyze_run(root)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root,'E05a')
            values=[json.loads(v) for v in (root/'timeline.jsonl').read_text('utf-8').splitlines()]
            values[-2].update(actual_lower_offset_ns=150000000000,actual_upper_offset_ns=150002000000)
            rows(root,'timeline.jsonl',values);resign(root)
            result=analyze_run(root)
            self.assertIsNotNone(result['primary']['H1']['variants'])
            self.assertIsNone(result['primary']['H3']['variants'])
            self.assertEqual(result['primary']['H3']['null_reason'],'primary_window_outside_phase')

    def test_final_guard_after_temporal_calculation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';primary_raw(root)
            def mutate(*args,**kwargs):
                result=analyze_periodic(*args,**kwargs)
                with (root/'client-events.jsonl').open('ab') as stream: stream.write(b' ')
                return result
            with patch('analysis.run_inputs.analyze_periodic',side_effect=mutate),self.assertRaises(ValueError): analyze_run(root)


if __name__=='__main__': unittest.main()
