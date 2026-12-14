import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from analysis.http_study import analyze, event_windows, metrics, NS
from analysis.http_study_effects import compare
from scripts.http_study_schedule import RR, LIF, DAE, NO_AGE, PEAK, schedule


def sample(rate, goodput=100, errors=0):
    return dict(sent=1000, violation_fraction=rate, goodput=goodput, error_fraction=errors)


class ReplayTests(unittest.TestCase):
    def test_slo_window_and_errors(self):
        rows = [dict(send_offset_ns=i, outcome=outcome, full_call_duration_ns=ms * 10**6)
                for i, outcome, ms in [(0, 'success', 100), (1, 'success', 101),
                                       (2, 'timeout', 1), (NS, 'success', 500)]]
        report = event_windows(rows, 0, 2 * NS, 0, 0, NS)
        self.assertEqual(report['100']['sent'], 3)
        self.assertEqual(report['100']['violation_fraction'], 2 / 3)
        self.assertEqual(report['100']['timely_goodput'], 1)
        self.assertEqual(report['101']['violation_fraction'], 1 / 3)
        self.assertIsNone(metrics([], 0, NS)['violation_fraction'])

    def test_guard_and_missing(self):
        pair = {LIF: sample(.01), RR: sample(.03)}
        self.assertEqual(compare('B', [pair] * 9)['status'], 'incomplete')
        result = compare('B', [pair] * 10)
        self.assertTrue(result['arithmetic_criterion'])
        self.assertAlmostEqual(result['intervals']['G1']['upper_95'], -.02)
        pair[LIF] = sample(.01, 97)
        self.assertFalse(compare('B', [pair] * 10)['arithmetic_criterion'])
        pair[RR] = sample(.03, 0)
        self.assertEqual(compare('B', [pair] * 10)['status'], 'undefined_log_goodput')

    def test_triples_share_draws_and_require_both(self):
        triples = [{DAE: sample(.1), NO_AGE: sample(.11 + i / 100), PEAK: sample(.09 - i / 100)}
                   for i in range(10)]
        result = compare('C', triples)
        self.assertEqual(result['direction'], {'C-age': True, 'C-Peak': False})
        self.assertFalse(result['joint'])
        self.assertAlmostEqual(result['intervals']['C-age']['two_sided_95'][1],
                               -result['intervals']['C-Peak']['two_sided_95'][0])
        del triples[0][PEAK]
        self.assertEqual(compare('C', triples)['status'], 'incomplete')

    def test_descriptive_controls(self):
        for scenario, a, b in [('D', DAE, NO_AGE), ('G', LIF, RR)]:
            result = compare(scenario, [{a: sample(i / 10), b: sample(.1)} for i in range(3)])
            self.assertEqual(result['span'], [-.1, .1])
            self.assertNotIn('intervals', result)

    @patch('analysis.http_study.inspect_run')
    def test_index_integrity_and_stage_isolation(self, inspect):
        block = schedule()['stages']['diagnostic']['blocks'][0]
        attempts = [dict(job=j['id'], root=str(i), inventory_sha256='a' * 64)
                    for i, j in enumerate(block['jobs'])]
        inspect.side_effect = lambda root, *_: dict(run_id=root.name, status='descriptive',
            common_sha256='b' * 64, inventory_sha256='a' * 64, primary=sample(.01))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'index.json'

            def replay():
                path.write_text(json.dumps(dict(attempts=attempts,
                    schedule_sha256='cfea3be4f21584bd871d0b52a177f9672627fb201bcc5677f095e908841d58d3')))
                return analyze(path)

            report = replay()
            self.assertEqual(report['coverage'][block['id']], 'complete_descriptive')
            self.assertTrue(all(v['status'] == 'incomplete' for v in report['main'].values()))
            attempts.append(dict(attempts[0], root='retry'))
            self.assertIn('repeated', replay()['coverage'][block['id']])
            attempts[-1]['root'] = '0'
            with self.assertRaisesRegex(ValueError, 'duplicate run'):
                replay()
            attempts[0]['inventory_sha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'inventory hash'):
                replay()
