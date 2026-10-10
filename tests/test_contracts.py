"""Synthetic contract fixtures; these are not research results."""
import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from scripts.validate_contracts import load_document, validate_document

ROOT = Path(__file__).resolve().parents[1]


class ContractTests(unittest.TestCase):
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
                     'routing-completion', 'routing-error', 'error-response', 'admin-response'):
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
                             ('a: 1\na: 2\n', '.yaml')):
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
