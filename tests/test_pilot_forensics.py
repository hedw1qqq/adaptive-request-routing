"""Synthetic regression tests; no claims about November pilot raw."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from analysis.pilot_forensics import inspect_run, summarize_pilot


def client(key, ns, duration, replica='replica-1'):
    return dict(run_id='pilot', request_id=key, send_offset_ns=ns,
                terminal_offset_ns=ns + duration, full_call_duration_ns=duration,
                outcome='success', replica_id=replica)


def router(key, replica='replica-1', *, active=False, changed=False, reason='policy'):
    return dict(run_id='pilot', request_id=key, selected_reason=reason,
                replica_id=replica, outcome='success', age_active=active, age_changes_winner=changed)


class PilotForensicsTests(unittest.TestCase):
    def test_client_cohort_per_replica_and_age_flags(self):
        clients = [client('before', 9, 1), client('a', 10, 20), client('b', 11, 150),
                   client('c', 12, 30, 'replica-2'), client('after', 30, 1)]
        routers = [router('before'), router('a'), router('b', active=True, changed=True),
                   router('c', 'replica-2', reason='explore'), router('after')]
        result = summarize_pilot(clients, routers, run_id='pilot', algorithm='p2c_dae', variant='default',
                                 start_ns=10, end_ns=30, slo_ns=100)
        self.assertEqual(result['totals']['requests'], 3)
        self.assertEqual(result['totals']['slo_violations'], 1)
        self.assertEqual(result['totals']['p95_success_full_call_ms'], .00015)
        self.assertEqual(result['by_selected_replica']['replica-1']['requests'], 2)
        self.assertEqual(result['selection'], {'policy': 2, 'explore': 1, 'reject': 0, 'no_router': 0})
        self.assertEqual(result['by_age_flag']['changed']['requests'], 1)
        self.assertFalse(result['causal_effect_estimated'])

    def test_no_age_flag_is_hypothetical_not_actual(self):
        clients = [client('a', 10, 20)]
        routers = [router('a', active=True, changed=True)]
        result = summarize_pilot(clients, routers, run_id='pilot', algorithm='p2c_dae', variant='no_age',
                                 start_ns=10, end_ns=20, slo_ns=100)
        self.assertEqual(result['age_flag_meaning'], 'hypothetical_age_if_enabled_single_decision')
        self.assertEqual(result['by_age_flag']['changed']['requests'], 1)

    def test_unknown_client_before_router_not_fabricated(self):
        result = summarize_pilot([client('a', 10, 20)], [], run_id='pilot', algorithm='p2c_peak_ewma',
                                 variant='default', start_ns=10, end_ns=20, slo_ns=100)
        self.assertEqual(result['selection']['no_router'], 1)
        self.assertIsNone(result['by_age_flag'])

    def test_success_mismatch_and_duplicate_are_rejected(self):
        for rows in ([router('a', 'replica-2')], [router('a'), router('a')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                summarize_pilot([client('a', 10, 20)], rows, run_id='pilot', algorithm='p2c_dae',
                                variant='default', start_ns=10, end_ns=20, slo_ns=100)

    def test_receipt_hash_bound_and_independent_original_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            c, r = client('a', 90_000_000_000, 120_000_000), router('a', active=True, changed=True)
            files = {'client-events.jsonl': json.dumps(c)+'\n', 'router.stdout': json.dumps(r)+'\n'}
            hashes = {}
            for name, body in files.items():
                (root / name).write_text(body, 'utf-8')
                hashes[name] = hashlib.sha256(body.encode()).hexdigest()
            (root / 'execution-receipt.json').write_text(json.dumps(dict(status='completed',run_id='pilot',
                                                       artifact_sha256=hashes)), 'utf-8')
            config_raw = json.dumps(dict(algorithm='p2c_dae',variant='default'))
            (root / 'resolved-config.json').write_text(config_raw, 'utf-8')
            hashes['resolved-config.json'] = hashlib.sha256(config_raw.encode()).hexdigest()
            (root / 'execution-receipt.json').write_text(json.dumps(dict(status='completed', run_id='pilot',
                                                       artifact_sha256=hashes)), 'utf-8')
            result = inspect_run(root, start_s=90, end_s=150, slo_ms=100)
            self.assertEqual(result['totals']['slo_violations'], 1)
            self.assertEqual(result['by_selected_replica']['replica-1']['policy_counters']['age_changes_winner'], 1)
            self.assertEqual(result['cohort_client_ns'], dict(start=90_000_000_000,end=150_000_000_000))
            (root / 'router.stdout').write_text(files['router.stdout'].replace('\n', ' \n'), 'utf-8')
            with self.assertRaisesRegex(ValueError, 'SHA256'):
                inspect_run(root, start_s=90, end_s=150, slo_ms=100)


if __name__ == '__main__':
    unittest.main()
