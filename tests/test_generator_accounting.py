"""Functional accounting guards, not a scientific exclusion classifier."""
import unittest

from tests.generator_check import arrival_accounting


class GeneratorAccountingTests(unittest.TestCase):
    def test_backpressure_gap_is_retained_without_fabricating_drops(self):
        summary = dict(planned=1200, actual=49, dropped_iterations=1149)
        result = arrival_accounting(summary, backpressure=True)
        self.assertEqual(result['unaccounted_planned'], 2)
        self.assertFalse(result['within_one_boundary_arrival'])
        self.assertFalse(result['research_results'])
        self.assertEqual(summary['dropped_iterations'], 1149)

    def test_normal_fixture_keeps_strict_boundary_guard(self):
        with self.assertRaises(AssertionError):
            arrival_accounting(dict(planned=1200, actual=49, dropped_iterations=1149))

    def test_observed_count_cannot_exceed_plan_under_backpressure(self):
        with self.assertRaises(AssertionError):
            arrival_accounting(dict(planned=10, actual=9, dropped_iterations=2), backpressure=True)
