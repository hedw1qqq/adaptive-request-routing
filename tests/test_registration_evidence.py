"""Synthetic referenced files prove integrity only, never pilot quality."""
from copy import deepcopy
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.registration_evidence import audit_registration_references
from scripts.artifact_retention import source_file
from tests.test_prepared_inputs import fixture


def refs(root):
    document,_=fixture(True,True)
    registration=document['registration']
    pilot=b'synthetic fixture, no measurements\n'
    (root/'synthetic.jsonl').write_bytes(pilot)
    selection=json.loads(registration['pilot_selection_json'])
    selection['inputs'][0]['sha256']=hashlib.sha256(pilot).hexdigest()
    raw=(json.dumps(selection,indent=2)+'\n').encode()
    registration['pilot_selection_json']=raw.decode()
    config=json.loads(registration['registration_json']);config['e09_source']['sha256']=hashlib.sha256(raw).hexdigest()
    registration['registration_json']=json.dumps(config)
    (root/'selection.json').write_bytes(raw)
    return registration


class RegistrationEvidenceTests(unittest.TestCase):
    def test_default_missing_and_referenced_integrity_scopes(self):
        registration=fixture(True)[0]['registration']
        status,observation=audit_registration_references(registration)
        self.assertEqual(status['status'],'pass');self.assertEqual(observation['scope'],'no_external_references')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);registration=refs(root)
            self.assertEqual(audit_registration_references(registration)[0]['status'],'unknown')
            status,observation=audit_registration_references(registration,root)
            self.assertEqual(status['status'],'pass')
            self.assertEqual(observation['scope'],'referenced_file_integrity_only')
            self.assertEqual(len(observation['files']),2);self.assertFalse(observation['research_results'])
            self.assertTrue(all(not Path(f['path']).is_absolute() for f in observation['files']))
            (root/'synthetic.jsonl').unlink()
            self.assertEqual(audit_registration_references(registration,root)[0]['status'],'unknown')

    def test_corruption_and_bounds_cannot_pass(self):
        for mutation in ('raw','selection','files','bytes','empty'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);registration=refs(root);options={}
                if mutation=='raw': (root/'synthetic.jsonl').write_bytes(b'contradiction')
                elif mutation=='selection': (root/'selection.json').write_bytes(b'{}')
                elif mutation=='files': options['max_files']=1
                elif mutation=='bytes': options['max_bytes']=1
                else: registration['pilot_selection_json']=None
                with self.assertRaises(ValueError): audit_registration_references(registration,root,**options)

    def test_unsafe_duplicate_and_case_alias_rejected_before_reads(self):
        for path in ('../outside','/absolute','dir/../file','x\\file','C:outside','a//b','a/./b','CON','a.'):
            with self.subTest(path=path),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);registration=refs(root)
                value=json.loads(registration['pilot_selection_json']);value['inputs'][0]['path']=path
                registration['pilot_selection_json']=json.dumps(value)
                with self.assertRaises(ValueError): audit_registration_references(registration,root)
        for alias in ('synthetic.jsonl','SYNTHETIC.jsonl'):
            with self.subTest(alias=alias),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);registration=refs(root)
                value=json.loads(registration['pilot_selection_json']);value['inputs'].append(deepcopy(value['inputs'][0]))
                value['inputs'][-1]['path']=alias;registration['pilot_selection_json']=json.dumps(value)
                with self.assertRaises(ValueError): audit_registration_references(registration,root)

    def test_supplied_root_without_registration_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(audit_registration_references(None)[0]['status'],'unknown')
            with self.assertRaises(ValueError): audit_registration_references(None,Path(tmp))

    def test_disappearance_after_read_is_contradiction_not_historical_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);registration=refs(root)
            @contextmanager
            def removed(path):
                with source_file(path) as stream:
                    yield stream
                if path.name=='synthetic.jsonl':
                    path.unlink()
                    raise FileNotFoundError('synthetic disappearance after successful read')
            with patch('scripts.registration_evidence.source_file',new=removed):
                with self.assertRaises(ValueError): audit_registration_references(registration,root)

    def test_nonregular_root_and_linked_parent_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);registration=refs(root)
            with self.assertRaises(ValueError): audit_registration_references(registration,root/'synthetic.jsonl')
            external=root/'outside';external.mkdir();(external/'payload').write_bytes(b'synthetic')
            linked=root/'linked'
            try: linked.symlink_to(external,target_is_directory=True)
            except OSError: self.skipTest('directory symlink privilege unavailable; hosted Linux exercises link')
            selection=json.loads(registration['pilot_selection_json']);selection['inputs'][0].update(path='linked/payload',sha256=hashlib.sha256(b'synthetic').hexdigest())
            raw=json.dumps(selection);registration['pilot_selection_json']=raw
            config=json.loads(registration['registration_json']);config['e09_source']['sha256']=hashlib.sha256(raw.encode()).hexdigest()
            registration['registration_json']=json.dumps(config);(root/'selection.json').write_text(raw,encoding='utf-8')
            with self.assertRaises(ValueError): audit_registration_references(registration,root)

    def test_prior_reference_mutation_during_next_read_cannot_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);registration=refs(root)
            @contextmanager
            def changed(path):
                if path.name=='synthetic.jsonl': (root/'selection.json').write_bytes(b'changed after prior hash')
                with source_file(path) as stream: yield stream
            with patch('scripts.registration_evidence.source_file',new=changed):
                with self.assertRaisesRegex(ValueError,'changed during audit'):
                    audit_registration_references(registration,root)


if __name__=='__main__': unittest.main()
