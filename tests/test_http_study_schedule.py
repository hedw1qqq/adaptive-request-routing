from collections import Counter
import json
import subprocess
import sys
import unittest

from scripts.http_study_schedule import schedule


class StudyScheduleTest(unittest.TestCase):
    def test_cli_budget_and_coverage(self):
        raw = subprocess.check_output([sys.executable, '-m', 'scripts.http_study_schedule'])
        plan = json.loads(raw)
        self.assertEqual(plan, schedule())
        self.assertFalse(plan['frozen'])
        self.assertFalse(plan['research_results'])
        expected = {'diagnostic': ({'B': 4, 'C': 6, 'D': 2}, 4140),
                    'main': ({'B': 20, 'C': 30, 'G': 6, 'D': 6}, 21310)}
        self.assertEqual(set(plan['stages']), set(expected))
        for stage, (coverage, seconds) in expected.items():
            data = plan['stages'][stage]
            actual = Counter(b['scenario'] for b in data['blocks'] for job in b['jobs'])
            self.assertEqual(actual, coverage)
            self.assertEqual(data['runs'], sum(coverage.values()))
            self.assertEqual(data['nominal_seconds'], seconds)

    def test_matched_blocks_and_position_balance(self):
        seeds = {1001, 1002, 1003}
        ids = set()
        for stage, data in schedule()['stages'].items():
            for scenario in 'BCGD':
                groups = [b for b in data['blocks'] if b['scenario'] == scenario]
                positions = Counter()
                for block in groups:
                    self.assertTrue(block['id'].startswith(f'{stage}/{scenario}/'))
                    self.assertEqual(set(block['seeds']), {'workload', 'routing', 'fault', 'order'})
                    for seed in block['seeds'].values():
                        self.assertNotIn(seed, seeds)
                        seeds.add(seed)
                    expected = [('round_robin', 'default'), ('p2c_lif', 'default')]
                    if scenario in 'CD':
                        expected = [('p2c_dae', 'default'), ('p2c_dae', 'no_age')]
                    if scenario == 'C':
                        expected.append(('p2c_peak_ewma', 'default'))
                    policies = [(j['algorithm'], j['variant']) for j in block['jobs']]
                    self.assertCountEqual(policies, expected)
                    positions.update(enumerate(policies))
                    for job in block['jobs']:
                        self.assertNotIn(job['id'], ids)
                        ids.add(job['id'])
                if groups:
                    for policy in expected:
                        counts = [positions[i, policy] for i in range(len(expected))]
                        self.assertLessEqual(max(counts) - min(counts), 1)
        self.assertEqual(len(ids), 74)
