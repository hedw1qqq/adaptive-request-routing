"""Offline schema I/O regression; never memoize validation of a document."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import validate_contracts as vc

ROOT = Path(__file__).resolve().parents[1]


class SchemaLoadingTests(unittest.TestCase):
    def test_repeated_records_do_not_reopen_schema(self):
        event = json.loads((ROOT / 'tests/fixtures/contracts/client-valid.json').read_text('utf-8'))
        vc.validate_document('client-event', event)
        original = Path.read_text
        reads = []

        def observed(path, *args, **kwargs):
            reads.append(path)
            return original(path, *args, **kwargs)

        with patch.object(Path, 'read_text', observed):
            for _ in range(100):
                vc.validate_document('client-event', copy.deepcopy(event))
        self.assertEqual(reads, [], 'schema file reopened for every event')

    def test_reused_schema_still_checks_mutated_objects_and_semantics(self):
        event = json.loads((ROOT / 'tests/fixtures/contracts/client-valid.json').read_text('utf-8'))
        vc.validate_document('client-event', event)
        for update in ({'unexpected': 1}, {'full_call_duration_ns': True},
                       {'full_call_duration_ms': float('nan')},
                       {'native_http_duration_ns': event['native_http_duration_ns'] + 1_000_000}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                vc.validate_document('client-event', event | update)
        config = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
        vc.validate_document('config', config)
        config['health']['probe_timeout_ms'] = config['health']['probe_interval_ms']
        with self.assertRaisesRegex(ValueError, 'probe timeout ordering'):
            vc.validate_document('config', config)

    def test_process_snapshot_is_isolated_by_root_and_fresh_process_reloads(self):
        vc.schema_registry()
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            roots = [Path(first), Path(second)]
            for root, minimum in zip(roots, (1, 2)):
                directory = root / 'schemas/v1'
                directory.mkdir(parents=True)
                (directory / 'synthetic-snapshot.schema.json').write_text(
                    json.dumps({'$schema': 'https://json-schema.org/draft/2020-12/schema',
                                '$id': 'urn:arr:synthetic-snapshot',
                                'type': 'integer', 'minimum': minimum}), encoding='utf-8')
            with patch.object(vc, 'ROOT', roots[0]):
                vc.validate_document('synthetic-snapshot', 1)
                schema = roots[0] / 'schemas/v1/synthetic-snapshot.schema.json'
                schema.write_bytes((roots[1] / 'schemas/v1/synthetic-snapshot.schema.json').read_bytes())
                vc.validate_document('synthetic-snapshot', 1)
            with patch.object(vc, 'ROOT', roots[1]), self.assertRaises(ValueError):
                vc.validate_document('synthetic-snapshot', 1)
            code = ('from pathlib import Path; import sys; '
                    'from scripts import validate_contracts as vc; '
                    'vc.ROOT=Path(sys.argv[1]); '
                    'vc.validate_document("synthetic-snapshot", 1)')
            result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code, str(roots[0])],
                                    cwd=ROOT, capture_output=True, text=True,
                                    encoding='utf-8', timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('ValueError', result.stderr)
            self.assertIn('minimum', result.stderr)
