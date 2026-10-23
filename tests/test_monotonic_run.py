"""Distinct functional receipt modes; synthetic contracts, no measurement evidence."""
from copy import deepcopy
import unittest

from scripts.monotonic_direct import CLOCK_SOURCE
from scripts.validate_contracts import validate_document


def receipt(compose=False):
    value = dict(schema_version=1, protocol_version=2,
        kind='owned_compose_monotonic_functional_execution' if compose else 'native_monotonic_functional_execution',
        run_id='synthetic_contract', status='completed', start_utc='2026-10-23T00:00:00Z',
        end_utc='2026-10-23T00:00:10Z', client_events=0,
        estimated_measurement_origin_utc='2026-10-23T00:00:01Z', measurement_duration_ms=1000,
        observed_completion_relation='after_conditional_upper', measurement_completion_verified=False,
        failure_reason=None, artifact_sha256={}, artifact_io_success=True,
        research_results=False, h1_eligible=False, h2_eligible=False, physical_complete=False,
        resource_verified=False, clock_source=CLOCK_SOURCE)
    if compose:
        value.update(project='arr-run-'+'a'*12, cleanup_verified=True,
                     settings_requests_verified=True, readiness_verified=True, source_verified=False)
    return value


class MonotonicRunContracts(unittest.TestCase):
    def test_separate_wire_and_legacy_rejection(self):
        for compose in (False, True):
            mode = 'compose' if compose else 'native'
            value = receipt(compose)
            validate_document(mode+'-monotonic-execution', value)
            with self.assertRaises(ValueError): validate_document(mode+'-execution', value)
            legacy = deepcopy(value)
            legacy.pop('clock_source')
            legacy['kind'] = 'owned_compose_functional_execution' if compose else 'native_functional_execution'
            validate_document(mode+'-execution', legacy)
            with self.assertRaises(ValueError): validate_document(mode+'-monotonic-execution', legacy)

    def test_no_mixed_source_or_fabricated_science(self):
        for compose in (False, True):
            name = ('compose' if compose else 'native')+'-monotonic-execution'
            for key, bad in [('clock_source', 'date_now_wall'), ('research_results', True),
                             ('h1_eligible', True), ('h2_eligible', True), ('artifact_io_success', False),
                             ('physical_complete', True), ('measurement_completion_verified', True)]:
                with self.subTest(compose=compose, key=key):
                    value = receipt(compose); value[key] = bad
                    with self.assertRaises(ValueError): validate_document(name, value)


if __name__ == '__main__':
    unittest.main()
