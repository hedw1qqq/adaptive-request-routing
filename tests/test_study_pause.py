import unittest

from analysis.study_pause import replay_pair
from tests.test_pause_replay import sample


def inputs():
    control, rows = sample()
    for c in control:
        for k in ('planned_ns', 'send_ns', 'receive_ns'):
            c[k] += 60_000_000_000
    binding = dict(conditional_lower_ns=3, conditional_upper_ns=8, conditional_interval_width_ns=5,
                   warmup_ns=90_000_000_000, producer=dict(run_id=rows[0]['run_id']))
    work = dict(profile='delay', short_ms=.000008, long_ms=1)
    return control, rows, binding, work


class StudyPause(unittest.TestCase):
    def test_odd_interval_and_demand(self):
        result = replay_pair(*inputs())
        self.assertEqual(result['pause'], [59_999_999_998, 60_000_000_006])
        self.assertEqual(result['resume'], [61_249_999_998, 61_250_000_006])
        self.assertEqual(result['successful_services'], 1)
        self.assertEqual(result['running_at_pause'], 1)
        self.assertEqual(result['queued_during_pause'], 0)
        self.assertTrue(result['within_10ms'])
        self.assertFalse(result['precision_verified'])

    def test_reject_inconsistent(self):
        for i in range(4):
            c, rows, b, work = inputs()
            if i == 0:
                work['short_ms'] = .01
            if i == 1:
                b['conditional_upper_ns'] += 1
            if i == 2:
                b['producer']['run_id'] = 'another'
            if i == 3:
                rows[1]['captured_multiplier'] = 2
            with self.assertRaises(ValueError):
                replay_pair(c, rows, b, work)

    def test_wide_binding(self):
        c, rows, b, work = inputs()
        b.update(conditional_upper_ns=10_000_003, conditional_interval_width_ns=10_000_000)
        self.assertFalse(replay_pair(c, rows, b, work)['within_10ms'])

    def test_receipt_requires_control_and_same_boot(self):
        from unittest.mock import Mock
        from analysis.study_pause import verify_pause
        control, rows, binding, workload = inputs()
        source = 'producer-binding.json'
        name = 'service-control.jsonl'
        files = {source: binding, name: control, 'replica-4.stdout': rows,
                 'boot-observations.jsonl': [rows[0].copy()],
                 'compose.json': {'services': {'replica-4': {'command': ['--research-pause']}}}}
        reader = Mock()
        reader.hashes = {k: 'a'*64 for k in files}
        reader.document.side_effect = reader.rows.side_effect = files.__getitem__
        receipt = dict(run_id=rows[0]['run_id'], artifact_sha256=reader.hashes.copy())
        config = dict(workload=workload, replicas=dict(count=4), events=[])
        args = reader, receipt, config, 90000, 270000, False
        self.assertTrue(verify_pause(*args)['within_10ms'])
        files['boot-observations.jsonl'][0]['boot_id'] = 'c'*32
        with self.assertRaises(ValueError):
            verify_pause(*args)
        files['boot-observations.jsonl'] = [rows[0]]
        del receipt['artifact_sha256'][name]
        with self.assertRaises(ValueError):
            verify_pause(*args)

    def test_arrival_during_pause(self):
        control, rows, binding, workload = inputs()
        rows[1].update(admit_offset_ns=7, start_offset_ns=1_250_000_005, queue_duration_ns=1_249_999_998,
                       service_duration_ns=5)
        workload['short_ms'] = .000005
        evidence = replay_pair(control, rows, binding, workload)
        self.assertEqual(evidence['running_at_pause'], 0)
        self.assertEqual(evidence['queued_during_pause'], 1)

    def test_standalone_windows(self):
        from analysis.http_study import pause_windows, NS
        evidence = replay_pair(*inputs())
        rows = [dict(send_offset_ns=150*NS+2, full_call_duration_ns=10, outcome='success')]
        windows = pause_windows(rows, 90*NS, 270*NS, evidence)
        self.assertEqual(windows['100']['sent'], 1)
        self.assertEqual(windows['lower']['sent'], 1)
        self.assertEqual(windows['upper']['sent'], 0)
        self.assertEqual(windows['100']['end_ns'] - windows['100']['start_ns'], 5*NS)

    def test_c_policy_defaults(self):
        from analysis.http_study import match_profile
        block = dict(scenario='C', seeds={})
        job = dict(algorithm='p2c_peak_ewma', variant='default')
        cfg = dict(**job, seeds={}, replicas=dict(count=4, workers=4, queue_capacity=64),
                   workload=dict(profile='delay', distribution='deterministic', mean_service_ms=10),
                   observations=dict(slo_ms=100), deadlines=dict(router_ms=2000, client_ms=2500),
                   arrivals=dict(stages=[dict(duration_s=180, rate_rps=100)]),
                   policy=dict(tau_ms=5000, epsilon=.02, beta=0))
        self.assertIsNone(match_profile(cfg, block, job, []))
        cfg['policy']['tau_ms'] = 10000
        self.assertEqual(match_profile(cfg, block, job, []), 'peak_parameters_mismatch')
        job.update(algorithm='p2c_dae', variant='no_age')
        cfg.update(job)
        cfg['policy'] = dict(tau_fast_ms=500, tau_slow_ms=5000, prior_ms=10, min_ms=.001, epsilon=.02, beta=0)
        self.assertIsNone(match_profile(cfg, block, job, []))
        cfg['policy']['beta'] = .5
        self.assertEqual(match_profile(cfg, block, job, []), 'dae_parameters_mismatch')
