"""Fresh batch-to-run joins; synthetic functional fixtures have no canonical identity."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts.artifact_retention import inventory
from scripts.canonical_manifest import seal_batch_run,verify_envelope
from tests.test_batch_verification import fixture


class BatchManifestTests(unittest.TestCase):
    def test_functional_batch_remains_unsealed_without_invented_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);before=inventory(root)
            run=next((root/'runs').iterdir()).name
            target=Path(tmp)/'seal';state=seal_batch_run(root,run,target)
            self.assertEqual(state['status'],'unsealed')
            projected=json.loads((target/'projection.json').read_bytes())
            self.assertIsNone(projected['fields']['block_id']);self.assertIsNone(projected['fields']['series'])
            report=json.loads((target/'verification.json').read_bytes())
            self.assertEqual(report['observations']['batch_binding']['batch_id'],'synthetic_batch')
            self.assertEqual(verify_envelope(target)['scope'],'storage_integrity_only')
            self.assertEqual(inventory(root),before)

    def test_foreign_run_rejected_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);target=Path(tmp)/'seal'
            with self.assertRaises(ValueError): seal_batch_run(root,'br_'+'f'*32,target)
            self.assertFalse(target.exists())

    def test_changed_sibling_cannot_publish_stale_batch_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);runs=sorted((root/'runs').iterdir());target=Path(tmp)/'seal'
            actual=verify_envelope
            def changed(stage,**options):
                result=actual(stage,**options)
                with (runs[1]/'k6.stdout').open('ab') as stream: stream.write(b'\n')
                return result
            with patch('scripts.canonical_manifest.verify_envelope',side_effect=changed):
                with self.assertRaises(ValueError): seal_batch_run(root,runs[0].name,target)
            self.assertFalse(target.exists());self.assertFalse(list(Path(tmp).glob('.arr-seal-*')))


if __name__=='__main__': unittest.main()
