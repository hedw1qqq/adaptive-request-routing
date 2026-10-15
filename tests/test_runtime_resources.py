import unittest

from scripts.runtime_resources import sampling_support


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
