"""Synthetic SDK reader/retention negatives; no source or measurement attestation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.artifact_retention import archive, restore, inventory, verify_archive
from scripts.verify_run import verify_run
from scripts.validate_contracts import validate_document
from scripts.canonical_manifest import seal_run, verify_envelope
from tests.test_monotonic_clock import binding
from tests.test_verify_run import run_fixture, resign


def document(root, name, value):
    (root / name).write_text(json.dumps(value)+'\n', encoding='utf8')


def fixture(root):
    run_fixture(root)
    bound = binding(); bound['warmup_ns'] = 0
    bound['estimated_measurement_origin_utc'] = bound['estimated_scenario_origin_utc']
    source = bound['producer']; run = source['run_id']
    proof = json.loads((root / 'execution-receipt.json').read_text('utf8'))
    proof.update(kind='owned_compose_monotonic_functional_execution', clock_source='k6_go_monotonic_spike_v1',
                 estimated_measurement_origin_utc=bound['estimated_measurement_origin_utc'])
    summary = json.loads((root / 'generator-summary.json').read_text('utf8')); summary.pop('k6_version')
    summary.update(kind='monotonic_generator_summary', **{k:source[k] for k in ('clock_source','clock_module','go_version','epoch_id')})
    ref = dict(kind='custom_monotonic_k6_reference', clock_source=source['clock_source'], path='/unavailable/sdk/k6-clock-spike',
        descriptor_path='/unavailable/sdk/report.json', bytes=4, sha256='a'*64, descriptor_sha256='b'*64,
        reported_version='synthetic custom k6/x/arrclock_spike [js]', base_k6_commit='e0887846143ab176d4b5483c9d52cf3b3e009f1a',
        go_version='go version go1.27.2 linux/amd64', source_verified=False)
    for name, value in [('producer-monotonic-anchor.json', source), ('producer-monotonic-binding.json', bound),
                        ('producer-reference.json', ref), ('generator-summary.json', summary), ('execution-receipt.json', proof)]:
        document(root, name, value)
    (root / 'producer-anchor.json').unlink(missing_ok=True)
    clients = [json.loads(l) for l in (root / 'client-events.jsonl').read_text('utf8').splitlines()]
    messages = ['ARR_MONO_BOUND_ANCHOR '+json.dumps(source)] + ['ARR_EVENT '+json.dumps(r) for r in clients] + ['ARR_MONO_SUMMARY '+json.dumps(summary)]
    (root / 'k6.stdout').write_text(''.join(json.dumps(dict(level='info', msg=m))+'\n' for m in messages), encoding='utf8')
    resign(root)


class MonotonicReaders(unittest.TestCase):
    def test_general_reader_keeps_external_source_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'run'; fixture(root)
            with patch('scripts.source_binding.bind_source', side_effect=AssertionError('legacy binder called')):
                report = verify_run(root, source_evidence={k:root for k in ('repo','build_root','binary_root','runner_root')})
            for name in ('integrity','execution','configuration','events','generator','clock_binding'):
                self.assertEqual(report['gates'][name]['status'], 'pass', (name,report['gates'][name]))
            self.assertEqual(report['gates']['source']['status'], 'unknown')
            self.assertFalse(report['h1_eligible']); self.assertFalse(report['h2_eligible'])

    def test_mixed_markers_epoch_missing_reference_and_forged_metadata_rejected(self):
        for case in ('legacy_marker','foreign_epoch','missing_reference','source_claim','wrong_source'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'run'; fixture(root)
                if case=='legacy_marker':
                    p=root/'k6.stdout'; p.write_text(p.read_text('utf8').replace('ARR_MONO_BOUND_ANCHOR ','ARR_ANCHOR '),encoding='utf8')
                elif case=='foreign_epoch':
                    p=root/'generator-summary.json'; value=json.loads(p.read_text('utf8'));value['epoch_id']='b'*32;document(root,p.name,value)
                    p=root/'k6.stdout';lines=p.read_text('utf8').splitlines();lines[-1]=json.dumps(dict(level='info',msg='ARR_MONO_SUMMARY '+json.dumps(value)));p.write_text('\n'.join(lines)+'\n',encoding='utf8')
                elif case=='missing_reference': (root/'producer-reference.json').unlink()
                elif case=='source_claim':
                    p=root/'producer-reference.json';value=json.loads(p.read_text('utf8'));value['source_verified']=True;document(root,p.name,value)
                else:
                    p=root/'execution-receipt.json';value=json.loads(p.read_text('utf8'));value['clock_source']='unknown';document(root,p.name,value)
                resign(root); report=verify_run(root)
                target='generator' if case in ('legacy_marker','foreign_epoch') else 'integrity' if case=='wrong_source' else 'execution'
                self.assertEqual(report['gates'][target]['status'],'fail',report['gates'])
                self.assertFalse(report['h1_eligible']);self.assertFalse(report['h2_eligible'])

    def test_storage_roundtrip_preserves_identity_without_external_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);root=parent/'run';fixture(root)
            original=inventory(root);bundle=parent/'run.zip';archive(root,bundle);verify_archive(bundle)
            destination=parent/'restored';restore(bundle,destination)
            self.assertEqual(inventory(destination),original)
            self.assertEqual(verify_run(destination)['gates']['source']['status'],'unknown')

    def test_canonical_reports_source_mode_without_stock_version_or_false_seal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run';fixture(root);destination=Path(tmp)/'envelope'
            state=seal_run(root,destination)
            self.assertFalse(state['sealed']);verify_envelope(destination)
            self.assertIn('source:unknown',state['blockers'])
            fields=json.loads((destination/'projection.json').read_text('utf8'))['fields']
            self.assertEqual(fields['full_call_clock']['source'],'k6_go_monotonic_spike_v1')
            self.assertIsNone(fields['full_call_clock']['error_bound_ns'])
            self.assertNotIn('k6',fields['versions'])
            self.assertEqual(fields['versions']['generator_clock_module'],'k6/x/arrclock_spike')

    def test_direct_source_binder_cannot_attest_sdk_via_legacy_evidence(self):
        from scripts.source_binding import bind_source
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run';fixture(root)
            report=bind_source(root,root,root,root,root)
            self.assertEqual(report['status'],'unknown');self.assertFalse(report['source_verified'])
            self.assertEqual(report['reasons'],['monotonic_executable_source_binding_unsupported'])

    def test_reference_paths_are_metadata_only_and_canonical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run';fixture(root);value=json.loads((root/'producer-reference.json').read_text('utf8'))
            validate_document('producer-monotonic-reference',value)
            for patch_value in (dict(path='../sdk'),dict(descriptor_path='/foreign/report.json'),dict(path='/sdk/$secret'),dict(bytes=True),dict(bytes=2**28)):
                with self.assertRaises(ValueError):validate_document('producer-monotonic-reference',value|patch_value)


if __name__=='__main__': unittest.main()
