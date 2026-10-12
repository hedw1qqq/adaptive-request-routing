"""Synthetic contract fixtures; these are not research results."""
import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from scripts.validate_contracts import load_document, validate_document

ROOT = Path(__file__).resolve().parents[1]


class ContractTests(unittest.TestCase):
    def test_health_timeout_must_fit_inside_probe_interval(self):
        config = load_document((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        config['health']['probe_timeout_ms'] = config['health']['probe_interval_ms']
        with self.assertRaises(ValueError):
            validate_document('config', config)

    def test_native_receipt_cannot_claim_scientific_or_completion_accuracy(self):
        receipt = dict(schema_version=1, protocol_version=2, kind='native_functional_execution',
                       run_id='synthetic_test_fixture', status='completed',
                       start_utc='2026-10-11T00:00:00Z', end_utc='2026-10-11T00:00:03Z',
                       client_events=1, estimated_measurement_origin_utc='2026-10-11T00:00:01Z',
                       measurement_duration_ms=2000, observed_completion_relation='before_conditional_lower',
                       measurement_completion_verified=False, failure_reason=None,
                       artifact_sha256={'k6.stdout': 'a'*64}, artifact_io_success=True,
                       research_results=False, h1_eligible=False, h2_eligible=False,
                       physical_complete=False, resource_verified=False)
        # Joined process end is diagnostic, even before the nominal interval.
        validate_document('native-execution', receipt)
        for key in ('measurement_completion_verified', 'research_results', 'h1_eligible',
                    'h2_eligible', 'physical_complete', 'resource_verified'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_document('native-execution', receipt | {key: True})
        for change in ({'artifact_io_success': False}, {'failure_reason': 'execution_failed'},
                       {'observed_completion_relation': None}, {'estimated_measurement_origin_utc': None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_document('native-execution', receipt | change)
        owned = receipt | dict(kind='owned_compose_functional_execution', project='arr-run-'+'a'*12,
                               cleanup_verified=True, readiness_verified=True,
                               settings_requests_verified=True, source_verified=False)
        validate_document('compose-execution', owned)
        for key in ('measurement_completion_verified', 'research_results', 'h1_eligible',
                    'h2_eligible', 'physical_complete', 'resource_verified', 'source_verified'):
            with self.subTest(owned=key), self.assertRaises(ValueError):
                validate_document('compose-execution', owned | {key: True})
        for key in ('cleanup_verified', 'readiness_verified', 'settings_requests_verified'):
            with self.subTest(owned=key), self.assertRaises(ValueError):
                validate_document('compose-execution', owned | {key: False})

    def test_producer_anchor_contract(self):
        anchor = dict(schema_version=1, protocol_version=2, kind='producer_anchor',
                      run_id='synthetic_test_fixture', scenario='work', iteration_index=0,
                      scenario_start_unix_ms=1010, observed_unix_ms=1011,
                      clock_probes=[dict(probe_id=f'p{i}', sent_unix_ms=1000+i*2, received_unix_ms=1002+i*2) for i in range(3)])
        validate_document('producer-anchor', anchor)
        validate_document('producer-anchor', anchor | {'clock_probes': []})
        for update in ({'iteration_index': 1}, {'observed_unix_ms': 1009}, {'scenario_start_unix_ms': 1005},
                       {'clock_probes': anchor['clock_probes'][:1]}, {'clock_probes': [anchor['clock_probes'][0]]*3},
                       {'observed_unix_ms': 9_007_199_254_740_991}, {'run_id': ' '}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_document('producer-anchor', anchor | update)

    def test_producer_binding_conditional_bounds(self):
        anchor = dict(schema_version=1, protocol_version=2, kind='producer_anchor',
                      run_id='synthetic_test_fixture', scenario='work', iteration_index=0,
                      scenario_start_unix_ms=1010, observed_unix_ms=1011,
                      clock_probes=[dict(probe_id=f'p{i}', sent_unix_ms=1000+i*2, received_unix_ms=1002+i*2) for i in range(3)])
        binding = dict(schema_version=1, protocol_version=2, kind='producer_clock_binding', producer=anchor,
                       host_probes=[dict(probe_id=f'p{i}', sent_unix_ms=1000+i*2, received_offset_ns=i*2_000_000,
                                        sending_offset_ns=i*2_000_000+1_000_000) for i in range(3)],
                       host_launch_utc='2026-10-10T00:00:00Z', host_receipt_utc='2026-10-10T00:00:01Z',
                       host_receipt_offset_ns=1_000_000_000, estimated_scenario_origin_utc='2026-10-10T00:00:00.0095Z',
                       estimated_measurement_origin_utc='2026-10-10T00:01:30.0095Z', warmup_ns=90_000_000_000,
                       conditional_lower_ns=7_000_000, conditional_upper_ns=12_000_000,
                       conditional_interval_width_ns=5_000_000, clock_error_bound_ns=None, h1_eligible=False, h2_eligible=False)
        validate_document('producer-binding', binding)
        for update in ({'conditional_lower_ns': 6_000_000}, {'conditional_interval_width_ns': 1},
                       {'host_receipt_offset_ns': 1}, {'clock_error_bound_ns': 1}, {'h1_eligible': True},
                       {'h2_eligible': True}, {'producer': anchor | {'clock_probes': []}},
                       {'host_launch_utc': '2026-10-10T00:00:00+01:00'}, {'host_launch_utc': 'invalid'},
                       {'warmup_ns': 9_007_199_254_740_991}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_document('producer-binding', binding | update)
        forged = copy.deepcopy(binding)
        forged['host_probes'][1]['sent_unix_ms'] += 1
        with self.assertRaises(ValueError):
            validate_document('producer-binding', forged)

    def test_timeline_relational_contract(self):
        base = dict(schema_version=1, protocol_version=2, run_id='synthetic_test_fixture',
                    event_id='degrade', target='replica-4', phase='measurement', action='state',
                    origin_utc='2026-10-10T12:00:00Z', planned_offset_ns=1_000_000_000,
                    attempted=True, sent_utc='2026-10-10T12:00:01Z', ack_utc='2026-10-10T12:00:01.003Z',
                    state=dict(service_multiplier=5, available=True, fail_probability=0), outcome='applied',
                    actual_lower_offset_ns=1_000_000_000, actual_upper_offset_ns=1_003_000_000,
                    anchor_uncertainty_ns=None, reported_applied_utc='2026-10-10T13:00:00Z',
                    reported_replica_offset_ns=5, failure_reason=None)
        validate_document('timeline', base)
        # Unsynchronized server UTC is diagnostic, never used to order host bounds.
        failed = base | dict(outcome='failed', failure_reason='deadline', ack_utc=None,
                             actual_lower_offset_ns=None, actual_upper_offset_ns=None,
                             reported_applied_utc=None, reported_replica_offset_ns=None)
        validate_document('timeline', failed)
        validate_document('timeline', failed | dict(attempted=False, sent_utc=None, failure_reason='canceled'))
        validate_document('timeline', base | dict(action='stop', state=None,
                                                 reported_applied_utc=None, reported_replica_offset_ns=None))
        for updates in ({'actual_upper_offset_ns': 1}, {'origin_utc': 'untrusted'},
                        {'sent_utc': '2026-10-10T12:00:00+03:00'}, {'target': ' '},
                        {'attempted': False}, {'reported_replica_offset_ns': None},
                        {'anchor_uncertainty_ns': -1}, {'phase': 'initialization'},
                        {'action': 'stop'}, {'failure_reason': 'deadline'}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                validate_document('timeline', base | updates)
        for updates in ({'actual_lower_offset_ns': 0}, {'failure_reason': None},
                        {'reported_applied_utc': base['reported_applied_utc']}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                validate_document('timeline', failed | updates)

    def test_initial_states_contract(self):
        base = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        base['initial_states'] = [dict(replica_id=e['id'], state=dict(service_multiplier=1, available=True, fail_probability=0)) for e in base['replicas']['endpoints']]
        base['initial_states'][3]['state']['service_multiplier'] = 5
        validate_document('config', base)
        for change in ('empty', 'partial', 'duplicate', 'order', 'multiplier', 'null'):
            d = copy.deepcopy(base)
            if change == 'empty': d['initial_states'] = []
            elif change == 'partial': d['initial_states'].pop()
            elif change == 'duplicate': d['initial_states'][1]['replica_id'] = 'replica-1'
            elif change == 'order': d['initial_states'].reverse()
            elif change == 'multiplier': d['initial_states'][3]['state']['service_multiplier'] = 0
            else: d['initial_states'][3]['state'] = None
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_document('config', d)
    def test_arrival_stage_contract(self):
        valid = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        valid['arrivals']['start_rate_rps'] = 200
        valid['arrivals']['stages'] = [{'duration_s': 420, 'rate_rps': 1100, 'transition': 'ramp'}]
        validate_document('config', valid)
        for change in ('transition', 'rate', 'duration', 'event_end'):
            d = copy.deepcopy(valid)
            if change == 'transition':
                d['arrivals']['stages'][0]['transition'] = 'guess'
            elif change == 'rate':
                d['arrivals']['stages'][0]['rate_rps'] = 500.5
            elif change == 'duration':
                d['arrivals']['stages'][0]['duration_s'] = .0001
            else:
                d['events'] = [dict(offset_s=420, event_id='after_end', replica_ids=['replica-1'], type='stop', state=None)]
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_document('config', d)

    def test_plan_registration_and_selection(self):
        valid = json.loads((ROOT / 'tests/fixtures/contracts/registration-synthetic.json').read_text('utf-8'))
        validate_document('plan-registration', valid)
        for update in ({'warmup_seconds': 0}, {'drain_seconds': 0}, {'cooldown_seconds': 0},
                       {'e09_rates': [.6, .8, 1]}, {'e09_rates': [.8, .8, 1.2]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_document('plan-registration', valid | update)
        reference = {'path': 'synthetic_test_fixture.jsonl', 'sha256': 'a' * 64}
        selected = valid | {'e09_rates': [.65, .85, 1.05], 'e09_source': reference}
        validate_document('plan-registration', selected)
        with self.assertRaises(ValueError):
            validate_document('plan-registration', selected | {'e09_rates': [1.05, .85, .65]})
        selection = {'schema_version': 1, 'protocol_version': 2, 'kind': 'e09_pilot_selection',
                     'pilot_block_ids': [1001, 1002, 1003], 'e09_rates': [.65, .85, 1.05], 'inputs': [reference]}
        validate_document('e09-pilot-selection', selection)
        for update in ({'inputs': []}, {'pilot_block_ids': [2001, 2002, 2003]},
                       {'e09_rates': [1.05, .85, .65]}, {'inputs': [reference, reference]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_document('e09-pilot-selection', selection | update)

    def test_load_plan_boundaries(self):
        valid = json.loads((ROOT / 'load/functional-plan.json').read_text('utf-8'))
        validate_document('load-plan', valid)
        for update in ({'unknown': 0}, {'workload_seed': '18446744073709551616'},
                       {'max_vus': valid['max_vus'] + 1}, {'graceful_stop_ms': 1},
                       {'index_offset': 2**53-1}, {'start_rate_rps': 0,
                        'stages': [{'duration_ms': 1000, 'target_rate_rps': 0}]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_document('load-plan', valid | update)

    def schema(self, name):
        schema = json.loads((ROOT / 'schemas' / 'v1' / f'{name}.schema.json').read_text('utf-8'))
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema)

    def test_schema_inventory(self):
        for name in ('config', 'work-request', 'work-response', 'admin-state', 'client-event',
                     'router-event', 'replica-event', 'health-event', 'policy-trace', 'timeline', 'manifest',
                     'generator-summary', 'load-plan', 'resource-sample', 'routing-config', 'routing-outcome',
                     'routing-completion', 'routing-error', 'error-response', 'admin-response',
                     'plan-registration', 'e09-pilot-selection', 'job-resolution', 'producer-anchor',
                     'producer-binding', 'replica-lifecycle'):
            with self.subTest(name=name):
                self.schema(name)

    def test_work_request_strict(self):
        validator = self.schema('work-request')
        valid = dict(schema_version=1, run_id='synthetic_test_fixture', request_id='r:1',
                     work_index=1, work_class='short')
        validator.validate(valid)
        for updates in ({'schema_version': 2}, {'work_index': -1}, {'work_class': 'oracle'},
                        {'extra': True}, {'request_id': ''}, {'work_index': 2**64}):
            with self.subTest(updates=updates):
                self.assertTrue(list(validator.iter_errors(valid | updates)))

    def test_explicit_config_and_variants(self):
        validator = self.schema('config')
        valid = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        validator.validate(valid)
        for path, value in ((('protocol_version',), 1), (('unknown',), 0),
                            (('variant',), 'with_age'), (('replicas', 'workers'), 0),
                            (('policy', 'beta'), 2), (('policy', 'tau_peak_ms'), 5000),
                            (('arrivals', 'reference_capacity_rps'), 0)):
            data = copy.deepcopy(valid)
            parent = data
            for part in path[:-1]:
                parent = parent[part]
            parent[path[-1]] = value
            with self.subTest(path=path):
                self.assertTrue(list(validator.iter_errors(data)))

    def test_client_two_intervals(self):
        validator = self.schema('client-event')
        event = json.loads((ROOT / 'tests/fixtures/contracts/client-valid.json').read_text('utf-8'))
        validator.validate(event)
        self.assertEqual(event['native_http_duration_ms'], 10.123456)
        self.assertEqual(event['native_http_duration_ns'], 10123456)
        unavailable = dict(event, native_http_duration_ns=None, native_http_duration_ms=None,
                           timing_null_reason='synthetic_missing_timing')
        validator.validate(unavailable)
        validate_document('client-event', unavailable)
        invalid = dict(event, native_http_duration_ns=-1)
        self.assertTrue(list(validator.iter_errors(invalid)))

    def test_public_outcome_rules(self):
        validator = self.schema('routing-config')
        config = dict(policy_id='round_robin', variant='default', max_inflight=4096,
                      feedback_penalty_ms=2000)
        validator.validate(config)
        self.assertTrue(list(validator.iter_errors(config | {'ewma': {'tau_ms': 2000}})))
        outcomes = self.schema('routing-outcome')
        outcomes.validate({'kind': 'client_cancel', 'attempted': False})
        outcomes.validate({'kind': 'not_sent', 'attempted': False})
        for invalid in ({'kind': 'not_sent', 'attempted': True},
                        {'kind': 'success', 'attempted': False}, {'kind': 'oracle', 'attempted': True}):
            self.assertTrue(list(outcomes.iter_errors(invalid)))

    def test_semantic_validation(self):
        valid = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        validate_document('config', valid)
        for change in ('duplicate_id', 'vus', 'timescales', 'variant_beta', 'events'):
            data = copy.deepcopy(valid)
            if change == 'duplicate_id':
                data['replicas']['endpoints'][1]['id'] = 'replica-1'
            elif change == 'vus':
                data['arrivals']['max_vus'] = 1
            elif change == 'timescales':
                data['policy']['tau_fast_ms'] = 6000
            elif change == 'variant_beta':
                data['variant'] = 'no_age'
            else:
                event = dict(offset_s=10, event_id='x', replica_ids=['replica-1'],
                             type='stop', state=None)
                data['events'] = [event, event]
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_document('config', data)

    def test_duplicate_keys_and_nonfinite_are_rejected(self):
        for body, suffix in (('{"a":1,"a":2}', '.json'), ('{"a":NaN}', '.json'),
                             ('a: 1\na: 2\n', '.yaml'), ('a: &x 1\nb: *x', '.yaml'),
                             ('1: value', '.yaml'), ('a: {<<: {b: 1}}', '.yaml')):
            with self.subTest(body=body), self.assertRaises(ValueError):
                load_document(body, suffix)

    def test_native_conversion_and_alias(self):
        event = json.loads((ROOT / 'tests/fixtures/contracts/client-valid.json').read_text('utf-8'))
        validate_document('client-event', event)
        for changes in ({'duration_ns': 0}, {'native_http_duration_ns': 10000000},
                        {'terminal_offset_ns': 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_document('client-event', event | changes)


if __name__ == '__main__':
    unittest.main()
