import json
from pathlib import Path
import unittest

from analysis.http_study import match_profile
from scripts.study_profiles import profile
from scripts.http_study_schedule import schedule


class StudyProfiles(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(Path('tests/fixtures/contracts/config-valid.json').read_text())

    def test_schedule(self):
        count = 0
        for stage in schedule()['stages'].values():
            for block in stage['blocks']:
                if block['scenario'] not in ('D', 'G'):
                    continue
                for job in block['jobs']:
                    count += 1
                    cfg = profile(self.base, job['id'], 150, 32, c3=100 if block['scenario'] == 'D' else None)
                    self.assertEqual(cfg['seeds'], block['seeds'])
                    events = [dict(action=e['type'], target=e['replica_ids'][0], outcome='applied',
                                   state=e['state'], planned_offset_ns=e['offset_s']*10**9)
                              for e in cfg['events']]
                    self.assertIsNone(match_profile(cfg, block, job, events))
                    rates = cfg['arrivals']['stages']
                    if block['scenario'] == 'G':
                        self.assertEqual([s['rate_rps'] for s in rates], [45, 105, 45, 165, 45])
                        self.assertEqual([e['offset_s'] for e in cfg['events']], [30, 105])
                    else:
                        self.assertFalse(events)
                        self.assertEqual(rates[0]['rate_rps'], 80)
                        self.assertEqual(cfg['workload']['long_fraction'], .05)
                    rates[-1]['transition'] = 'ramp'
                    self.assertIsNotNone(match_profile(cfg, block, job, events))
        self.assertEqual(count, 14)

    def test_d_rate_uses_c3_and_warmup_uses_c4(self):
        job = 'diagnostic/D/01/p2c_dae/default'
        with self.assertRaises(ValueError):
            profile(self.base, job, 1500, 3000)
        for c3, rate in ((999, 799), (1000, 800), (1124, 800), (1125, 900), (1300, 1000)):
            rates = profile(self.base, job, 1500, 3000, c3=c3)['arrivals']
            self.assertEqual(rates['reference_capacity_rps'], 1500)
            self.assertEqual(rates['start_rate_rps'], rate)

    def test_bounds_and_isolation(self):
        job = 'main/G/01/round_robin/default'
        cfg = profile(self.base, job, 10, 16, functional=True)
        self.assertNotEqual(cfg['seeds'], profile(self.base, job, 10, 16)['seeds'])
        self.assertEqual(self.base['events'], [])
        for bad in (job.replace('/G/', '/B/'), 'unknown'):
            with self.assertRaises(ValueError):
                profile(self.base, bad, 10, 16)

    def test_slots_use_local_service_intervals_including_warmup(self):
        from analysis.http_study import slot_counts
        events = [dict(request_id=str(i), admit_offset_ns=a, start_offset_ns=s, end_offset_ns=e)
                  for i, (a,s,e) in enumerate([(0,1,7),(3,4,10),(5,7,12),(12,13,14)])]
        self.assertEqual(slot_counts(events, {'1','2','3'}, 2), {1: 1, 2: 1, 0: 1})
        with self.assertRaises(ValueError):
            slot_counts(events, {'2'}, 1)

    def test_matched_d_pair_has_no_hidden_fault(self):
        block = next(b for b in schedule()['stages']['diagnostic']['blocks'] if b['scenario'] == 'D')
        self.base['events'] = []
        pair = [profile(self.base, j['id'], 1500, 3000, c3=1150) for j in block['jobs']]
        for cfg in pair:
            self.assertTrue(all(s['state'] == dict(available=True, fail_probability=0,
                                service_multiplier=1) for s in cfg['initial_states']))
            self.assertEqual(cfg['policy'].pop('beta'), 0 if cfg.pop('variant') == 'no_age' else .5)
        self.assertEqual(*pair)
        job = block['jobs'][0]
        bad = profile(self.base, job['id'], 1500, 3000, c3=1150)
        bad['initial_states'][3]['state']['service_multiplier'] = 5
        self.assertEqual(match_profile(bad, block, job, []), 'unhealthy_initial_state')

    def test_multiplier_at_start_not_admission_or_completion(self):
        from analysis.http_study import check_multiplier
        changes = [(30, 5), (105, 1)]
        for t, m in [(29, 1), (30, 5), (30, 1), (100, 5), (106, 1)]:
            check_multiplier(t, m, changes)
        with self.assertRaises(ValueError):
            check_multiplier(100, 1, changes)
        with self.assertRaises(ValueError):
            check_multiplier(100, 5, [])

    def test_diagnostics_join_by_request_not_clock(self):
        from tempfile import TemporaryDirectory
        from analysis.http_study import profile_diagnostics
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def stream(name, records):
                (root / name).write_bytes(b''.join((json.dumps(r)+'\n').encode() for r in records))
            stream('timeline.jsonl', [])
            stream('router.stdout', [dict(request_id='x', replica_id='replica-1', selected_reason='policy',
                                         n_before=1, age_active=True, age_changes_winner=False)])
            stream('policy-traces.jsonl', [dict(request_id='x', candidates=[
                dict(n_before=1, oldest_age_ns=9), dict(n_before=0, oldest_age_ns=0)])])
            cfg = profile(self.base, 'diagnostic/D/01/p2c_dae/default', 10, 16, c3=10)
            for endpoint in cfg['replicas']['endpoints']:
                data = [dict(boot_id='local')]
                if endpoint['id'] == 'replica-1':
                    data.append(dict(boot_id='local', request_id='x', work_class='long', admit_offset_ns=3,
                                     start_offset_ns=5, end_offset_ns=100, queue_duration_ns=2,
                                     captured_multiplier=1))
                stream(endpoint['id']+'.stdout', data)
            rows = [dict(request_id='x', send_offset_ns=10**9, outcome='success', full_call_duration_ns=10)]
            rep = profile_diagnostics(root, cfg, rows, 10**9)
            self.assertEqual(rep['phases'][0]['queue_total_ns'], 2)
            self.assertEqual(rep['sampled_candidates_by_n'][1]['max_age_ns'], 9)
            self.assertEqual(rep['physical_classes'], {'long': 1})
            self.assertEqual(rep['policy_n_before'], {1: 1})
