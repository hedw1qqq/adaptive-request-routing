"""Conditional native precision arithmetic; supplied bounds are not evidence."""
from copy import deepcopy
import unittest

from analysis.precision import native_precision_requirement


def references(dae=10000000,no_age=8000000):
    return {name:{block:value for block in (1001,1002,1003)} for name,value in (('dae',dae),('no_age',no_age))}


class PrecisionTests(unittest.TestCase):
    def test_minimum_matched_reference_and_integer_boundary(self):
        refs=references();refs['no_age'][1002]=4000000;before=deepcopy(refs)
        passed=native_precision_requirement(20000,refs)
        self.assertTrue(passed['criterion_satisfied']);self.assertEqual(passed['required_max_error_ns'],20000)
        self.assertFalse(native_precision_requirement(20001,refs)['criterion_satisfied'])
        self.assertEqual(refs,before)
        self.assertFalse(passed['precision_evidence_verified']);self.assertFalse(passed['h2_eligible'])

    def test_absolute_fifty_microsecond_cap_is_independent_of_large_reference(self):
        refs=references(20000000,30000000)
        self.assertTrue(native_precision_requirement(50000,refs)['criterion_satisfied'])
        self.assertFalse(native_precision_requirement(50001,refs)['criterion_satisfied'])

    def test_unknown_bound_cannot_be_replaced_by_clock_resolution(self):
        result=native_precision_requirement(None,references())
        self.assertIsNone(result['criterion_satisfied'])
        self.assertEqual(result['null_reason'],'native_error_bound_unknown')
        self.assertEqual(result['required_max_error_ns'],40000)

    def test_missing_zero_or_nonpositive_reference_is_measurement_limited(self):
        for mutation in ('missing','null','zero','empty'):
            refs=references()
            if mutation=='missing': refs['dae'].pop(1002)
            elif mutation=='null': refs['no_age'][1001]=None
            elif mutation=='zero': refs['dae'][1003]=0
            else: refs=None
            with self.subTest(mutation=mutation):
                result=native_precision_requirement(0,refs)
                self.assertIsNone(result['criterion_satisfied'])
                self.assertIsNotNone(result['null_reason'])

    def test_fractional_limit_is_not_rounded_into_a_false_pass(self):
        refs=references(199,199)
        result=native_precision_requirement(1,refs)
        self.assertEqual(result['required_max_error_ns'],.995)
        self.assertFalse(result['criterion_satisfied'])

    def test_invalid_units_peak_reference_and_foreign_blocks_rejected(self):
        for bound,refs in [(True,references()),(-1,references()),(1.0,references()),
                           (0,dict(dae={1001:1},peak={1001:1})),(0,dict(dae={2001:1},no_age={})),
                           (0,dict(dae={1001:True},no_age={})),(0,dict(dae={1001:-1},no_age={}))]:
            with self.subTest(bound=bound,refs=refs),self.assertRaises(ValueError): native_precision_requirement(bound,refs)


if __name__=='__main__': unittest.main()
