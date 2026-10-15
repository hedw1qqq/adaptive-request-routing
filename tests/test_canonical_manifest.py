import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.canonical_manifest import seal_run, verify_envelope, publish_envelope, REQUIRED_GATES
from scripts.artifact_retention import inventory,index_bytes
from scripts.validate_contracts import validate_document
from scripts.verify_run import verify_run
from tests.test_verify_run import run_fixture, resign


class CanonicalManifestTests(unittest.TestCase):
    def test_failed_optional_capture_remains_explicitly_unsealed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            run_fixture(root/'raw')
            (root/'raw/environment-before.json').write_text('{}\n')
            resign(root/'raw')
            state=seal_run(root/'raw',root/'seal')
            self.assertEqual(state['status'],'unsealed')
            self.assertIn('manifest_projection_input_invalid',state['blockers'])

    def test_rehashed_invalid_projection_format_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            run_fixture(root/'raw')
            seal_run(root/'raw',root/'seal')
            path=root/'seal/projection.json'
            projected=json.loads(path.read_text())
            projected.update(status='not-a-projection-status',fields=None)
            path.write_text(json.dumps(projected)+'\n')
            hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'seal').iterdir() if p.name!='checksums.sha256'}
            (root/'seal/checksums.sha256').write_text(''.join(h+'  '+n+'\n' for n,h in sorted(hashes.items())),encoding='utf-8',newline='')
            with self.assertRaises(ValueError): verify_envelope(root/'seal')

    def test_pass_labels_cannot_fill_missing_source_job_and_machine_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            run_fixture(root/'raw')
            report=verify_run(root/'raw')
            report['gates']={k:{'status':'pass','reasons':[]} for k in REQUIRED_GATES}
            with patch('scripts.canonical_manifest.verify_run',return_value=report):
                state=seal_run(root/'raw',root/'seal')
            self.assertEqual(state['status'],'unsealed')
            self.assertIn('committed_source_unavailable',state['blockers'])
            self.assertIn('job_identity_unavailable',state['blockers'])
            self.assertIn('environment.virtualization:unavailable',state['blockers'])

    def test_synthetic_ready_projection_materializes_nonrecursive_storage_only(self):
        # Format/publication fixture ONLY: these facts are not measured evidence.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_fixture(root/'raw')
            index = inventory(root/'raw')
            receipt = json.loads((root/'raw/execution-receipt.json').read_text())
            config = json.loads((root/'raw/resolved-config.json').read_text())
            manifest = dict(schema_version=1,protocol_version=2,run_id=receipt['run_id'],experiment_id=config['experiment_id'],
                algorithm=config['algorithm'],variant=config['variant'],scenario=config['scenario'],series='functional',block_id=1,status='valid',
                start_utc=receipt['start_utc'],end_utc=receipt['end_utc'],commit='a'*40,dirty=False,
                config_sha256=hashlib.sha256((root/'raw/resolved-config.json').read_bytes().rstrip(b'\n')).hexdigest(),seeds=config['seeds'],
                versions={'fixture':'synthetic'},images={'fixture':'sha256:'+'b'*64},
                environment=dict(os='synthetic',kernel='synthetic',architecture='synthetic',cpu_model='synthetic',logical_cpus=1,ram_bytes=1,
                    virtualization='synthetic',network_mode='synthetic',power_plan=None,resource_config=config['resources']),
                phases=dict(warmup_start_ns=0,measurement_start_ns=0,measurement_end_ns=10**9,drain_end_ns=6*10**9),workload=config['workload'],exclusions=[],
                artifact_sha256={'payload/'+e['path']:e['sha256'] for e in index['files']},
                full_call_clock=dict(source='synthetic',resolution_ns=None,error_bound_ns=None,evidence=None),
                native_clock=dict(source='synthetic',resolution_ns=None,error_bound_ns=None,evidence=None),fault_uncertainty_ns=None,precision_evidence=None)
            validate_document('manifest',manifest)
            report = dict(schema_version=1,protocol_version=2,kind='observed_run_verification',research_results=False,h1_eligible=False,h2_eligible=False,
                          run_id=receipt['run_id'],input_inventory_sha256=hashlib.sha256(index_bytes(index)).hexdigest(),
                          gates={k:{'status':'pass','reasons':[]} for k in REQUIRED_GATES})
            projected = dict(schema_version=1,protocol_version=2,kind='canonical_manifest_projection',run_id=receipt['run_id'],status='ready',
                             blockers=[],fields=manifest,research_results=False)
            descriptors=[]
            real_open=os.open
            def tracked_open(path,*args,**kwargs):
                descriptor=real_open(path,*args,**kwargs)
                if 'payload' in Path(os.fsdecode(path)).parts: descriptors.append(descriptor)
                return descriptor
            try:
                with patch('scripts.canonical_manifest.source_file',side_effect=OSError('source unavailable')),patch('scripts.canonical_manifest.os.open',side_effect=tracked_open):
                    with self.assertRaises(OSError): publish_envelope(root/'raw',root/'failed',index,report,projected)
            finally:
                leaked=[]
                for descriptor in descriptors:
                    try: os.fstat(descriptor)
                    except OSError: continue
                    leaked.append(descriptor)
                    os.close(descriptor)
            self.assertEqual(leaked,[])
            self.assertFalse((root/'failed').exists())
            self.assertEqual(list(root.glob('.arr-seal-*')),[])
            publish_envelope(root/'raw',root/'seal',index,report,projected)
            result = verify_envelope(root/'seal')
            self.assertEqual(result['status'],'sealed')
            self.assertEqual(result['scope'],'storage_integrity_only')
            self.assertFalse(result['scientific_eligibility_verified'])
            self.assertEqual(inventory(root/'seal/payload'),index)
            self.assertNotIn('manifest.json',manifest['artifact_sha256'])
            self.assertNotIn('checksums.sha256',manifest['artifact_sha256'])
            checksums = (root/'seal/checksums.sha256').read_text()
            self.assertIn('  manifest.json\n',checksums)
            self.assertNotIn('  checksums.sha256\n',checksums)
            (root/'seal/payload/client-events.jsonl').write_bytes(b'{}\n')
            with self.assertRaises(ValueError): verify_envelope(root/'seal')

    def test_incomplete_evidence_publishes_only_explicit_unsealed_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_fixture(root/'raw')
            before = {p.name:p.read_bytes() for p in (root/'raw').iterdir()}
            state = seal_run(root/'raw',root/'seal')
            self.assertEqual(state['status'],'unsealed')
            self.assertFalse((root/'seal/manifest.json').exists())
            self.assertFalse((root/'seal/payload').exists())
            self.assertEqual(verify_envelope(root/'seal')['status'],'unsealed')
            self.assertEqual(before,{p.name:p.read_bytes() for p in (root/'raw').iterdir()})
            with self.assertRaises(ValueError): seal_run(root/'raw',root/'seal')
            (root/'empty').mkdir()
            with self.assertRaises(ValueError): seal_run(root/'raw',root/'empty')
            self.assertEqual(list((root/'empty').iterdir()),[])

    def test_checksum_corruption_extra_member_and_inside_source_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_fixture(root/'raw')
            with self.assertRaises(ValueError): seal_run(root/'raw',root/'raw/seal')
            seal_run(root/'raw',root/'seal')
            (root/'seal/extra.json').write_text('{}')
            with self.assertRaises(ValueError): verify_envelope(root/'seal')
            (root/'seal/extra.json').unlink()
            (root/'seal/verification.json').write_bytes(b'{}\n')
            with self.assertRaises(ValueError): verify_envelope(root/'seal')


if __name__=='__main__': unittest.main()
