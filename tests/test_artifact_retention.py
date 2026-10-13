"""Synthetic storage fixtures; no scientific observations or validity claims."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import hashlib
import struct
import io
from unittest.mock import patch
from scripts import artifact_retention as retention

from scripts.artifact_retention import RetentionError, inventory, archive, restore, verify_archive, publish_directory, checksums, index_bytes


def source_fixture(root):
    root.mkdir()
    (root / 'input').mkdir()
    (root / 'input' / 'config.json').write_text('{"fixture":true}\n', 'utf-8')
    (root / 'client-events.jsonl').write_text('{"synthetic":true}\n', 'utf-8')
    (root / 'execution-receipt.json').write_text(json.dumps(dict(schema_version=1,
        protocol_version=2, kind='functional_batch_execution', batch_id='synthetic_storage',
        status='aborted', research_results=False, artifact_sha256={})), 'utf-8')


class RetentionTests(unittest.TestCase):
    def test_forged_directory_metadata_rejected_before_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / 'many.zip'
            with zipfile.ZipFile(bundle, 'w') as target:
                for i in range(10): target.writestr(f'payload/{i}', b'x')
            original = bundle.read_bytes()
            for field, value in [('size', (8 << 20) + 1), ('count', 1)]:
                with self.subTest(field=field):
                    data = bytearray(original)
                    if field == 'size': struct.pack_into('<I', data, len(data) - 22 + 12, value)
                    else:
                        struct.pack_into('<H', data, len(data) - 22 + 8, value)
                        struct.pack_into('<H', data, len(data) - 22 + 10, value)
                    bundle.write_bytes(data)
                    with patch.object(retention.zipfile, 'ZipFile', side_effect=AssertionError('parser reached')):
                        with self.assertRaises(RetentionError): verify_archive(bundle, max_files=1)

    def test_copy_refuses_short_or_growing_input_with_bounded_writes(self):
        for data, size in [(b'abc', 4), (b'abcdef', 3)]:
            with self.subTest(data=data, size=size):
                target = io.BytesIO()
                with self.assertRaises(RetentionError): retention.copy_exact(io.BytesIO(data), target, size)
                self.assertLessEqual(len(target.getvalue()), size)

    def test_source_growth_never_copies_past_inventory_byte_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'source'; source_fixture(root)
            original_inventory, original_write = retention.inventory, zipfile._ZipWriteFile.write
            written, snapshots = [], []
            def mutate_after_snapshot(*args, **kwargs):
                result = original_inventory(*args, **kwargs)
                if not snapshots:
                    snapshots.append(result)
                    (root / 'client-events.jsonl').write_bytes(b'x' * 8192)
                return result
            def counted_write(target, data):
                written.append(len(data))
                return original_write(target, data)
            with patch.object(retention, 'inventory', side_effect=mutate_after_snapshot), \
                    patch.object(zipfile._ZipWriteFile, 'write', counted_write):
                with self.assertRaises(RetentionError): archive(root, parent / 'run.zip', max_bytes=4096)
            self.assertLessEqual(sum(written), snapshots[0]['total_bytes'])
            self.assertFalse((parent / 'run.zip').exists())
            self.assertEqual(list(parent.glob('.arr-retain-*')), [])

    def test_member_limit_rejected_before_zipfile_parses_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / 'many.zip'
            with zipfile.ZipFile(bundle, 'w') as target:
                for i in range(100): target.writestr(f'payload/{i}', b'x')
            with patch.object(retention.zipfile, 'ZipFile', side_effect=AssertionError('parser reached')):
                with self.assertRaises(RetentionError): verify_archive(bundle, max_files=1)

    def test_receipt_requires_present_payload_and_strict_sha256(self):
        for name, digest in [('missing.jsonl', None), ('missing.jsonl', '0' * 64),
                             ('client-events.jsonl', None), ('client-events.jsonl', 123),
                             ('client-events.jsonl', 'A' * 64)]:
            with self.subTest(name=name, digest=digest), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'source'; source_fixture(root)
                receipt = root / 'execution-receipt.json'
                value = json.loads(receipt.read_text('utf-8'))
                value['artifact_sha256'] = {name: digest}
                receipt.write_text(json.dumps(value), 'utf-8')
                with self.assertRaises(RetentionError): inventory(root)

    def test_secret_filename_refused_independent_of_case(self):
        for name in ['.ENV', '.Env.local', 'private.PEM', 'private.KEY']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'source'; source_fixture(root)
                (root / name).write_text('synthetic fixture', 'utf-8')
                with self.assertRaises(RetentionError): inventory(root)

    def test_inventory_and_round_trip_preserve_all_bytes_and_invalid_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = parent / 'source'
            source_fixture(root)
            before = inventory(root)
            self.assertFalse(before['research_results'])
            self.assertEqual(before['receipt_identity']['status'], 'aborted')
            bundle = parent / 'run.zip'
            archive(root, bundle)
            self.assertEqual(verify_archive(bundle), before)
            target = parent / 'restored'
            restore(bundle, target)
            self.assertEqual(inventory(target), before)
            self.assertEqual(inventory(root), before)
            for entry in before['files']:
                self.assertEqual((root / entry['path']).read_bytes(), (target / entry['path']).read_bytes())

    def test_existing_destination_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'source'; source_fixture(root)
            target = parent / 'run.zip'; target.write_bytes(b'foreign')
            with self.assertRaises(RetentionError):
                archive(root, target)
            self.assertEqual(target.read_bytes(), b'foreign')

    def test_secret_refused_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'source'; source_fixture(root)
            credential = 'ghp_' + 'x' * 36
            (root / 'stderr.log').write_text(credential, 'utf-8')
            with self.assertRaises(RetentionError) as error:
                inventory(root)
            self.assertNotIn(credential, str(error.exception))

    def test_unsafe_zip_rejected_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); bundle = parent / 'bad.zip'
            with zipfile.ZipFile(bundle, 'w') as output:
                output.writestr('../escape', 'bad')
            target = parent / 'output'
            with self.assertRaises(RetentionError):
                restore(bundle, target)
            self.assertFalse(target.exists())
            self.assertFalse((parent / 'escape').exists())

    def test_file_limit_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'source'; source_fixture(root)
            with self.assertRaises(RetentionError):
                inventory(root, max_files=1)

    def test_atomic_publish_refuses_even_empty_foreign_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); stage = parent / 'stage'; stage.mkdir()
            (stage / 'owned').write_text('owned', 'utf-8')
            foreign = parent / 'foreign'; foreign.mkdir()
            with self.assertRaises(RetentionError):
                publish_directory(stage, foreign)
            self.assertTrue(stage.exists())
            self.assertEqual(list(foreign.iterdir()), [])

    def test_nested_receipt_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'source'; source_fixture(root)
            child = root / 'runs' / 'child'; child.mkdir(parents=True)
            payload = b'original\n'
            (child / 'raw.jsonl').write_bytes(b'changed\n')
            (child / 'execution-receipt.json').write_text(json.dumps(dict(
                schema_version=1, protocol_version=2, kind='owned_compose_functional_execution',
                run_id='synthetic_child', status='completed', artifact_sha256={
                'raw.jsonl': hashlib.sha256(payload).hexdigest()})), 'utf-8')
            with self.assertRaises(RetentionError):
                inventory(root)

    def test_corrupt_member_refused_before_restore_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'source'; source_fixture(root)
            good, bad = parent / 'good.zip', parent / 'bad.zip'
            archive(root, good)
            with zipfile.ZipFile(good) as original, zipfile.ZipFile(bad, 'w') as changed:
                for member in original.infolist():
                    data = original.read(member)
                    if member.filename == 'payload/client-events.jsonl':
                        data = b'X' + data[1:]
                    changed.writestr(member, data)
            with self.assertRaises(RetentionError):
                restore(bad, parent / 'output')
            self.assertFalse((parent / 'output').exists())

    def test_forged_inventory_identity_rejected_even_with_matching_index_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'source'; source_fixture(root)
            good, bad = parent / 'good.zip', parent / 'bad.zip'
            archive(root, good)
            with zipfile.ZipFile(good) as original, zipfile.ZipFile(bad, 'w') as changed:
                index = json.loads(original.read('retention-manifest.json'))
                index['receipt_identity']['id'] = 'foreign'
                raw = index_bytes(index)
                for member in original.infolist():
                    data = original.read(member)
                    if member.filename == 'retention-manifest.json': data = raw
                    if member.filename == 'checksums.sha256': data = checksums(index, raw)
                    changed.writestr(member, data)
            with self.assertRaises(RetentionError):
                verify_archive(bad)

    def test_case_alias_and_duplicates_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            for names in [('payload/A', 'payload/a'), ('payload/a', 'payload/a')]:
                bundle = parent / ('aliases.zip' if names[0] != names[1] else 'duplicates.zip')
                with zipfile.ZipFile(bundle, 'w') as output:
                    for name in names: output.writestr(name, 'bad')
                with self.assertRaises(RetentionError): verify_archive(bundle)
