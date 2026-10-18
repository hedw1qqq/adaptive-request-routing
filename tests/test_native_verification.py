"""General native audit on synthetic fixtures; no experimental results."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.artifact_retention import inventory
from scripts.verify_run import verify_run
from tests.test_verify_run import run_fixture, resign
from tests.test_replica_observation import fixture as replica_fixture


def document(root, name, value):
    (root/name).write_text(json.dumps(value)+'\n', encoding='utf-8')


def rows(root, name, values):
    (root/name).write_text(''.join(json.dumps(value)+'\n' for value in values), encoding='utf-8')


def fixture(root):
    run_fixture(root)
    receipt = json.loads((root/'execution-receipt.json').read_text('utf-8'))
    for key in ('project', 'cleanup_verified', 'readiness_verified', 'settings_requests_verified', 'source_verified'):
        receipt.pop(key)
    receipt['kind'] = 'native_functional_execution'
    for path in list(root.iterdir()):
        if path.name.endswith('.stdout') and path.name != 'k6.stdout' or path.name in ('policy-traces.jsonl', 'health-events.jsonl'):
            path.unlink()
    run = receipt['run_id']
    config = json.loads((root/'resolved-config.json').read_text('utf-8'))
    ids = [endpoint['id'] for endpoint in config['replicas']['endpoints']]
    document(root, 'admin-targets.json', [dict(id=replica, origin=f'http://localhost:{9000+i}') for i, replica in enumerate(ids)])
    document(root, 'k6-config.json', {})
    rows(root, 'boot-observations.jsonl', [replica_fixture()[0] | {'replica_id': replica} for replica in ids])
    utc = '2026-10-11T00:00:00Z'
    rows(root, 'timeline.jsonl', [dict(schema_version=1, protocol_version=2, run_id=run,
        event_id=f'init-state-{i}', target=replica, phase='initialization', action='state', origin_utc=utc,
        planned_offset_ns=0, attempted=True, sent_utc=utc, ack_utc=utc,
        state=dict(service_multiplier=1, available=True, fail_probability=0), outcome='applied',
        actual_lower_offset_ns=0, actual_upper_offset_ns=0, anchor_uncertainty_ns=None,
        reported_applied_utc=utc, reported_replica_offset_ns=0, failure_reason=None) for i, replica in enumerate(ids)])
    anchor = dict(schema_version=1, protocol_version=2, kind='producer_anchor', run_id=run, scenario='work',
        iteration_index=0, scenario_start_unix_ms=1000, observed_unix_ms=1100,
        clock_probes=[dict(probe_id=f'p{i}', sent_unix_ms=900, received_unix_ms=900) for i in range(3)])
    binding = dict(schema_version=1, protocol_version=2, kind='producer_clock_binding', producer=anchor,
        host_probes=[dict(probe_id=f'p{i}', sent_unix_ms=900, received_offset_ns=100000000, sending_offset_ns=100000000) for i in range(3)],
        host_launch_utc=utc, host_receipt_utc=utc, host_receipt_offset_ns=300000000,
        estimated_scenario_origin_utc=utc, estimated_measurement_origin_utc=receipt['estimated_measurement_origin_utc'],
        warmup_ns=0, conditional_lower_ns=198000000, conditional_upper_ns=202000000,
        conditional_interval_width_ns=4000000, clock_error_bound_ns=None, h1_eligible=False, h2_eligible=False)
    document(root, 'producer-anchor.json', anchor)
    document(root, 'producer-binding.json', binding)
    raw = (root/'k6.stdout').read_text('utf-8').splitlines()
    raw[0] = json.dumps(dict(level='info', msg='ARR_ANCHOR '+json.dumps(anchor)))
    (root/'k6.stdout').write_text('\n'.join(raw)+'\n', encoding='utf-8')
    (root/'k6.stderr').write_bytes(b'')
    document(root, 'execution-receipt.json', receipt)
    resign(root)


class NativeVerificationTests(unittest.TestCase):
    def test_completed_native_has_client_evidence_and_independent_unknowns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'raw'; fixture(root); before = inventory(root)
            report = verify_run(root)
            self.assertEqual(report.get('receipt_kind'), 'native_functional_execution')
            for key in ('integrity', 'execution', 'configuration', 'generator', 'timeline', 'clock_binding'):
                self.assertEqual(report['gates'][key]['status'], 'pass', (key, report))
            for key in ('events', 'physical', 'source', 'runtime', 'resources', 'resource_coverage', 'precision', 'measurement_completion'):
                self.assertEqual(report['gates'][key]['status'], 'unknown', key)
            self.assertEqual(report['observations']['native_clients']['terminal_count'], 1)
            self.assertFalse(report['h1_eligible']); self.assertFalse(report['h2_eligible'])
            self.assertEqual(inventory(root), before)

    def test_rehashed_corruption_never_passes(self):
        for mutation, expected in [('duplicate_client', 'events'), ('raw', 'generator'), ('foreign_boot', 'timeline'),
            ('duplicate_boot', 'timeline'), ('missing_boot', 'timeline'), ('admin_alias', 'configuration'),
            ('credential', 'configuration'), ('process_fault', 'configuration'), ('binding', 'clock_binding'),
            ('extra_payload', 'execution'), ('unlisted_payload', 'execution')]:
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw'; fixture(root)
                if mutation=='duplicate_client':
                    path=root/'client-events.jsonl'; path.write_bytes(path.read_bytes()*2)
                elif mutation=='raw': (root/'k6.stdout').write_text('ARR_SUMMARY {}\n', encoding='utf-8')
                elif mutation in ('foreign_boot','duplicate_boot','missing_boot'):
                    boots=[json.loads(line) for line in (root/'boot-observations.jsonl').read_text('utf-8').splitlines()]
                    if mutation=='foreign_boot': boots[0]['run_id']='foreign'
                    elif mutation=='duplicate_boot': boots.append(boots[0])
                    else: boots.pop()
                    rows(root,'boot-observations.jsonl',boots)
                elif mutation in ('admin_alias','credential'):
                    targets=json.loads((root/'admin-targets.json').read_text('utf-8'))
                    targets[1]['origin']='http://LOCALHOST:9000/' if mutation=='admin_alias' else 'http://name@localhost:9001'
                    document(root,'admin-targets.json',targets)
                elif mutation=='process_fault':
                    c=json.loads((root/'resolved-config.json').read_text('utf-8'))
                    c['events']=[dict(event_id='stop',offset_s=0,type='stop',replica_ids=['replica-1'],state=None)]
                    document(root,'resolved-config.json',c)
                    r=json.loads((root/'resolution.json').read_text('utf-8'));r['config']=c;document(root,'resolution.json',r)
                elif mutation=='binding':
                    binding=json.loads((root/'producer-binding.json').read_text('utf-8'));binding['conditional_upper_ns']+=1
                    document(root,'producer-binding.json',binding)
                else: (root/'router.stdout' if mutation=='extra_payload' else root/'unlisted.txt').write_bytes(b'extra')
                resign(root)
                if mutation=='unlisted_payload':
                    r=json.loads((root/'execution-receipt.json').read_text('utf-8'));r['artifact_sha256'].pop('unlisted.txt');document(root,'execution-receipt.json',r)
                report=verify_run(root)
                self.assertEqual(report['gates'][expected]['status'],'fail',report)

    def test_native_does_not_invoke_compose_source_binder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            evidence=dict(repo=tmp,build_root=tmp,binary_root=tmp,runner_root=tmp)
            with patch('scripts.source_binding.bind_source',side_effect=AssertionError('wrong scope')):
                report=verify_run(root,source_evidence=evidence)
            self.assertEqual(report['gates']['source'],dict(status='unknown',reasons=['native_source_binding_unsupported']))

    def test_cancellation_preserves_partial_counts_without_inventing_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            r=json.loads((root/'execution-receipt.json').read_text('utf-8'))
            r.update(status='aborted',failure_reason='parent_canceled')
            document(root,'execution-receipt.json',r)
            (root/'generator-summary.json').unlink()
            raw=(root/'k6.stdout').read_text('utf-8').splitlines();(root/'k6.stdout').write_text('\n'.join(raw[:-1])+'\n',encoding='utf-8')
            resign(root)
            report=verify_run(root)
            self.assertEqual(report['receipt_status'],'aborted')
            self.assertEqual(report['gates']['execution']['status'],'fail')
            self.assertEqual(report['gates']['generator']['status'],'unknown')
            self.assertIsNone(report['observations']['arrival_counts']['planned'])
            self.assertEqual(report['observations']['native_clients']['terminal_count'],1)

    def test_canceled_before_first_terminal_keeps_absence_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            r=json.loads((root/'execution-receipt.json').read_text('utf-8'))
            r.update(status='aborted',failure_reason='parent_canceled',client_events=0)
            document(root,'execution-receipt.json',r)
            for name in ('generator-summary.json','client-events.jsonl'): (root/name).unlink()
            raw=(root/'k6.stdout').read_text('utf-8').splitlines()
            (root/'k6.stdout').write_text(raw[0]+'\n',encoding='utf-8');resign(root)
            report=verify_run(root)
            self.assertEqual(report['gates']['events']['status'],'unknown')
            self.assertEqual(report['gates']['generator']['status'],'unknown')
            self.assertEqual(report['gates']['clock_binding']['status'],'pass')
            self.assertEqual(report['observations']['native_clients']['status'],'unknown')
            self.assertFalse(report['observations']['native_clients']['stream_present'])
            # A receipt claiming a lost terminal must fail, even after rehashing.
            r=json.loads((root/'execution-receipt.json').read_text('utf-8'));r['client_events']=1
            document(root,'execution-receipt.json',r)
            self.assertEqual(verify_run(root)['gates']['events']['status'],'fail')

    def test_aggregate_event_budget_and_receipt_kind_cannot_bypass_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            self.assertEqual(verify_run(root,max_events=1)['gates']['timeline']['status'],'fail')
            r=json.loads((root/'execution-receipt.json').read_text('utf-8'))
            r['kind']='owned_compose_functional_execution';document(root,'execution-receipt.json',r)
            self.assertEqual(verify_run(root)['gates']['execution']['status'],'fail')

    def test_completed_zero_terminal_receipt_preserves_known_drops(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            r=json.loads((root/'execution-receipt.json').read_text('utf-8'));r['client_events']=0
            document(root,'execution-receipt.json',r);(root/'client-events.jsonl').unlink()
            summary=json.loads((root/'generator-summary.json').read_text('utf-8'))
            summary.update(actual=0,terminal=0,iterations=0,dropped_iterations=1,achieved_rate_rps=0)
            document(root,'generator-summary.json',summary)
            raw=(root/'k6.stdout').read_text('utf-8').splitlines()
            (root/'k6.stdout').write_text(raw[0]+'\nARR_SUMMARY '+json.dumps(summary)+'\n',encoding='utf-8');resign(root)
            report=verify_run(root)
            self.assertEqual(report.get('run_id'),r['run_id'])
            self.assertEqual(report['gates']['execution']['status'],'pass')
            self.assertEqual(report['gates']['generator']['status'],'fail')
            self.assertEqual(report['observations']['arrival_counts'],dict(planned=1,actual=0,dropped=1,gap=0))
            self.assertEqual(report['gates']['events']['status'],'unknown')


if __name__=='__main__': unittest.main()
