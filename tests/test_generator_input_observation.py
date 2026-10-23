import copy
import hashlib
import unittest

from scripts.generator_input_observation import audit_generator_inputs


def fixture():
    payloads, files = {}, {}
    for name in ('core.mjs','workload.mjs'):
        raw=('synthetic '+name).encode()
        payload='generator-'+name
        payloads[payload]=payloads['input/load/'+name]=raw
        files[name]=dict(payload=payload,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
    before=dict(schema_version=1,protocol_version=2,kind='generator_input_snapshot',phase='before',status='captured',research_results=False,files=files)
    return before,before | dict(phase='after',status='unchanged'),payloads


class GeneratorInputObservationTests(unittest.TestCase):
    def test_explicit_sdk_closure_never_inferred_from_files(self):
        before, after, payloads = fixture()
        for name in ('monotonic-core.mjs', 'monotonic-bound-core.mjs', 'monotonic-bound-workload.mjs'):
            raw = ('synthetic '+name).encode()
            before['files'][name] = dict(payload='generator-'+name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            payloads['generator-'+name] = payloads['input/load/'+name] = raw
        source = 'k6_go_monotonic_spike_v1'
        self.assertEqual(audit_generator_inputs(before, after, payloads, clock_source=source)['status'], 'pass')
        for options in ({}, dict(clock_source='unknown')):
            with self.assertRaises(ValueError): audit_generator_inputs(before, after, payloads, **options)
        with self.assertRaises(ValueError):
            audit_generator_inputs(before, after, {k:v for k,v in payloads.items() if k != 'input/load/monotonic-core.mjs'}, clock_source=source)

    def test_matching_copies_are_not_source_proof(self):
        before,after,payloads=fixture()
        report=audit_generator_inputs(before,after,payloads)
        self.assertEqual(report['status'],'pass')
        self.assertFalse(report['source_verified'])
        self.assertEqual(report['files'],before['files'])

    def test_missing_corrupt_or_changed_inputs_rejected(self):
        for target in ('generator-core.mjs','input/load/core.mjs'):
            before,after,payloads=fixture()
            for changed in (payloads | {target:b'changed'}, {k:v for k,v in payloads.items() if k!=target}):
                with self.assertRaises((ValueError,KeyError)): audit_generator_inputs(before,after,changed)

    def test_metadata_contract_and_unknown_extra_files_rejected(self):
        for field,value in [('phase','before'),('status','invalid'),('research_results',True),('schema_version',True)]:
            before,after,payloads=fixture()
            with self.assertRaises(ValueError): audit_generator_inputs(before,after | {field:value},payloads)
        before,after,payloads=fixture()
        after=copy.deepcopy(after); after['files']['core.mjs']['bytes']=True
        with self.assertRaises(ValueError): audit_generator_inputs(before,after,payloads)
        before,after,payloads=fixture()
        with self.assertRaises(ValueError): audit_generator_inputs(before,after,payloads | {'foreign':b'x'})
