"""Local SDK retention fixtures do not establish compiler trust or clock accuracy."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import sdk_dependency as dep
from tests.test_monotonic_direct import descriptor


class SDKDependencyTests(unittest.TestCase):
    def setup_dependency(self, root):
        source = root / 'source'
        source.mkdir()
        binary = descriptor(source)
        expected = dep.mono.descriptor(binary)
        destination = root / 'dependency'
        dep.capture(binary, destination)
        return binary, expected, destination

    def test_roundtrip_ignores_old_reference_paths_and_preserves_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary, expected, destination = self.setup_dependency(root)
            expected['path'] = '/nonexistent/foreign-machine/k6'
            expected['descriptor_path'] = '/nonexistent/foreign-machine/report.json'
            observed = dep.verify(destination, expected)
            self.assertEqual((destination / 'k6-clock-spike').read_bytes(), binary.read_bytes())
            self.assertEqual((destination / 'report.json').read_bytes(), binary.with_name('report.json').read_bytes())
            self.assertEqual(observed['path'], str(destination / 'k6-clock-spike'))
            result = dep.audit(destination, expected)
            self.assertEqual(result['status'], 'PASS')
            self.assertEqual(result['scope'], 'local_dependency_integrity_only')
            for key in dep.FLAGS:
                self.assertIs(result[key], False)

    def test_missing_unknown_but_incomplete_corrupt_or_foreign_fail(self):
        for mode in ('missing_file', 'binary', 'descriptor', 'index', 'checksums', 'extra', 'foreign'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                _, expected, destination = self.setup_dependency(root)
                if mode == 'missing_file':
                    (destination / 'report.json').unlink()
                elif mode in ('binary', 'descriptor', 'index', 'checksums'):
                    name = dict(binary='k6-clock-spike', descriptor='report.json',
                                index=dep.MANIFEST, checksums='checksums.sha256')[mode]
                    path = destination / name
                    path.write_bytes(path.read_bytes() + b'corruption')
                elif mode == 'extra':
                    (destination / 'extra').mkdir()
                elif mode == 'foreign':
                    expected['sha256'] = '0' * 64
                self.assertEqual(dep.audit(destination, expected)['status'], 'FAIL')
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(dep.audit(Path(temporary) / 'absent')['status'], 'UNKNOWN')

    def test_never_overwrites_existing_destination_or_copies_into_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary, _, destination = self.setup_dependency(root)
            before = (destination / dep.MANIFEST).read_bytes()
            for target in (destination, binary.parent / 'child', root):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    dep.capture(binary, target)
            self.assertEqual((destination / dep.MANIFEST).read_bytes(), before)

    def test_late_source_mutation_prevents_publication(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'source'
            source.mkdir()
            binary = descriptor(source)
            destination = root / 'dependency'
            recheck = dep.mono.recheck
            def mutate(reference):
                binary.write_bytes(binary.read_bytes() + b'late mutation')
                recheck(reference)
            with patch.object(dep.mono, 'recheck', side_effect=mutate), self.assertRaises(ValueError):
                dep.capture(binary, destination)
            self.assertFalse(destination.exists())
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['source'])

    def test_late_metadata_mutation_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            _, expected, destination = self.setup_dependency(Path(temporary))
            original = dep.mono.descriptor
            def mutate(path):
                result = original(path)
                meta = destination / dep.MANIFEST
                meta.write_bytes(meta.read_bytes() + b' ')
                return result
            with patch.object(dep.mono, 'descriptor', side_effect=mutate):
                self.assertEqual(dep.audit(destination, expected)['status'], 'FAIL')

    def test_descriptor_change_and_scientific_promotion_rejected(self):
        for mode in ('descriptor', 'source_verified', 'accuracy_verified', 'schema_bool'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                _, _, destination = self.setup_dependency(root)
                if mode == 'descriptor':
                    path = destination / 'report.json'
                    value = json.loads(path.read_text())
                    value['reported_version'] += ' changed'
                else:
                    path = destination / dep.MANIFEST
                    value = json.loads(path.read_text())
                    value['schema_version' if mode == 'schema_bool' else mode] = True
                path.write_text(json.dumps(value))
                self.assertEqual(dep.audit(destination)['status'], 'FAIL')

    def test_symlink_dependency_is_not_missing_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            link = root / 'link'
            try:
                link.symlink_to(root / 'absent', target_is_directory=True)
            except OSError:
                self.skipTest('symlink creation unavailable')
            self.assertEqual(dep.audit(link)['status'], 'FAIL')

    def test_nonobject_or_boolean_schema_descriptor_returns_fail(self):
        for value in ([], 42, None, True, 'descriptor'):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as temporary:
                _, _, destination = self.setup_dependency(Path(temporary))
                (destination / 'report.json').write_text(json.dumps(value))
                self.assertEqual(dep.audit(destination)['status'], 'FAIL')
        with tempfile.TemporaryDirectory() as temporary:
            _, _, destination = self.setup_dependency(Path(temporary))
            path = destination / 'report.json'
            value = json.loads(path.read_text())
            value['schema_version'] = True
            path.write_text(json.dumps(value))
            self.assertEqual(dep.audit(destination)['status'], 'FAIL')


if __name__ == '__main__':
    unittest.main()
