"""Synthetic SDK parent/child source contracts, never measured workloads."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.artifact_retention import inventory, archive, restore
from scripts.batch_verification import verify_batch, audit_and_publish_batch, verify_index
from tests.test_batch_verification import fixture as stock_batch, read, doc, digest
from tests.test_monotonic_readers import fixture as sdk_run
from tests.test_verify_run import resign


def fixture(root, *, before_dispatch=False):
    stock_batch(root, counts=(2,), before_dispatch=before_dispatch)
    with tempfile.TemporaryDirectory() as temporary:
        seed = Path(temporary) / 'sdk'
        sdk_run(seed)
        parent = read(seed, 'producer-reference.json')
        for child in (root / 'runs').iterdir():
            project = read(child, 'execution-receipt.json')['project']
            assigned = {name: read(child, name) for name in ('resolution.json', 'resolved-config.json', 'load-plan.json')}
            for source in seed.iterdir():
                raw = source.read_bytes().replace(b'synthetic_test_fixture', child.name.encode())
                (child / source.name).write_bytes(raw)
            for name, value in assigned.items(): doc(child, name, value)
            (child / 'producer-anchor.json').unlink(missing_ok=True)
            receipt = read(child, 'execution-receipt.json')
            receipt['project'] = project
            doc(child, 'execution-receipt.json', receipt)
            resign(child)
        doc(root, 'producer-reference.json', parent)
    refresh(root)
    return parent


def refresh(root):
    rows = [json.loads(line) for line in (root / 'batch-ledger.jsonl').read_text().splitlines()]
    for row in rows:
        if row['phase'] == 'finished' and row['receipt_sha256'] is not None:
            row['receipt_sha256'] = digest(root / 'runs' / row['run_id'] / 'execution-receipt.json')
    (root / 'batch-ledger.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    receipt = read(root, 'execution-receipt.json')
    receipt.update(kind='functional_monotonic_batch_execution', clock_source='k6_go_monotonic_spike_v1')
    receipt['artifact_sha256'] = {name: digest(root / name) for name in
        ('batch-ledger.jsonl', 'batch-schedule.json', 'producer-reference.json') if (root / name).is_file()}
    doc(root, 'execution-receipt.json', receipt)


class MonotonicBatchTests(unittest.TestCase):
    def test_sdk_batch_source_index_and_retention_keep_scientific_unknown(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / 'batch'
            fixture(root)
            report = verify_batch(root)
            for gate in ('integrity', 'schedule', 'ledger', 'run_binding', 'producer_source'):
                self.assertEqual(report['gates'][gate]['status'], 'pass', (gate, report['gates']))
            self.assertFalse(report['scientific_eligibility_verified'])
            self.assertTrue(all(r['verification']['gates']['source']['status'] == 'unknown' for r in report['runs'].values()))
            index = parent / 'index'
            audit_and_publish_batch(root, index)
            self.assertEqual(verify_index(index)['scope'], 'storage_integrity_only')
            before = inventory(root)
            bundle = parent / 'batch.zip'
            archive(root, bundle)
            restored = parent / 'restored'
            restore(bundle, restored)
            self.assertEqual(inventory(restored), before)
            self.assertEqual(verify_batch(restored, recorded_root=str(root.absolute()))['gates']['run_binding']['status'], 'pass')

    def test_mixed_or_unbound_sdk_reference_is_not_accepted(self):
        for mode in ('foreign-child', 'legacy-child', 'wrong-clock', 'missing-parent', 'unbound-parent'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / 'batch'
                fixture(root)
                child = next((root / 'runs').iterdir())
                if mode == 'foreign-child':
                    ref = read(child, 'producer-reference.json')
                    ref['sha256'] = 'f' * 64
                    doc(child, 'producer-reference.json', ref)
                    resign(child)
                    refresh(root)
                elif mode == 'legacy-child':
                    value = read(child, 'execution-receipt.json')
                    value['kind'] = 'owned_compose_functional_execution'
                    value.pop('clock_source')
                    doc(child, 'execution-receipt.json', value)
                    refresh(root)
                elif mode == 'missing-parent':
                    (root / 'producer-reference.json').unlink()
                    refresh(root)
                else:
                    value = read(root, 'execution-receipt.json')
                    if mode == 'wrong-clock': value['clock_source'] = 'legacy'
                    else: value['artifact_sha256'].pop('producer-reference.json')
                    doc(root, 'execution-receipt.json', value)
                try:
                    report = verify_batch(root)
                except ValueError:
                    continue  # Root inventory rejects forged/missing declared payload first.
                self.assertTrue(any(v['status'] == 'fail' for v in report['gates'].values()), report['gates'])

    def test_aborted_before_dispatch_can_preserve_missing_source_as_unknown(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'batch'
            fixture(root, before_dispatch=True)
            (root / 'producer-reference.json').unlink()
            refresh(root)
            report = verify_batch(root)
            self.assertEqual(report['gates']['producer_source']['status'], 'unknown')
            self.assertFalse(report['research_results'])


if __name__ == '__main__':
    unittest.main()
