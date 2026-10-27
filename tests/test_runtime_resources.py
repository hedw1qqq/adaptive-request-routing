import unittest

from scripts.runtime_resources import sampling_support,cpu_bandwidth_request,POLICY


class CPUBandwidthRequestTests(unittest.TestCase):
    def test_non_object_settings_and_spec_fail_instead_of_unknown(self):
        for observed,requested in [(None,{}),([],{}),({},None),({},[]),({},True)]:
            with self.subTest(observed=observed,requested=requested),self.assertRaises(ValueError):cpu_bandwidth_request(observed,requested)

    def test_legacy_absence_is_unknown_and_does_not_invent_zero(self):
        observed={'service':'router'}
        result=cpu_bandwidth_request(observed,{})
        self.assertEqual(result,dict(status='unknown',reasons=['cpu_bandwidth_not_observed'],observed=None))
        self.assertEqual(observed,{'service':'router'});self.assertEqual(POLICY['id'],'runtime_resources_v2')

    def test_unlimited_representations_are_preserved_without_enforcement_claim(self):
        for quota,period in [(0,0),(-1,100000),(0,100000)]:
            value=dict(nano_cpus=0,quota_us=quota,period_us=period)
            result=cpu_bandwidth_request(dict(cpu_bandwidth=value),{})
            self.assertEqual(result,dict(status='pass',reasons=[],observed=value))
            self.assertIsNot(result['observed'],value)

    def test_partial_malformed_limits_and_spec_overrides_are_rejected(self):
        valid=dict(nano_cpus=0,quota_us=0,period_us=0)
        invalid=[None,{},dict(nano_cpus=0,quota_us=0),valid|dict(extra=0)]
        invalid.extend(valid|{key:value} for key,value in [('nano_cpus',True),('nano_cpus',0.0),('nano_cpus',10**9),
            ('nano_cpus','0'),('quota_us',None),('quota_us',100000),('quota_us',-2),('period_us',-1),('period_us',1<<63)])
        for value in invalid:
            with self.subTest(value=value),self.assertRaises(ValueError):cpu_bandwidth_request(dict(cpu_bandwidth=value),{})
        for key in ('cpus','cpu_quota','cpu_period'):
            with self.subTest(key=key),self.assertRaises(ValueError):cpu_bandwidth_request(dict(cpu_bandwidth=valid),{key:0})


class SamplingSupportTests(unittest.TestCase):
    def test_complete_bracket_and_gap_are_conditional_sampling_support(self):
        rows = [(0, 1, 'boot-a'), (3, 4, 'boot-a'), (6, 7, 'boot-a')]
        report = sampling_support(rows, 2, 5, 2)
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(report['max_worst_gap_ns'], 4)
        self.assertEqual(report['generation_count'], 1)

    def test_missing_bracket_large_gap_and_boot_reset_are_unknown(self):
        for rows, reason in [([(3,4,'a'),(6,7,'a')], 'missing_left_bracket'),
                             ([(0,1,'a'),(3,4,'a')], 'missing_right_bracket'),
                             ([(0,1,'a'),(6,7,'a')], 'sampling_gap'),
                             ([(0,1,'a'),(3,4,'b'),(6,7,'b')], 'generation_transition')]:
            with self.subTest(reason=reason):
                report = sampling_support(rows, 2, 5, 2)
                self.assertEqual(report['status'], 'unknown')
                self.assertIn(reason, report['reasons'])

    def test_uncertain_support_is_not_collapsed_to_point(self):
        report = sampling_support([(0,3,'a'),(4,7,'a')], 2, 5, 10)
        self.assertEqual(report['status'], 'unknown')
        self.assertIn('missing_left_bracket', report['reasons'])
        self.assertIn('missing_right_bracket', report['reasons'])

    def test_invalid_bounds_and_bool_offsets_rejected(self):
        for rows in ([(True,2,'a')], [(3,2,'a')], [(3,4,'a'),(0,1,'a')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                sampling_support(rows, 2, 5, 2)


if __name__ == '__main__': unittest.main()
