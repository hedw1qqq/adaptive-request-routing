"""Explicit ns source contracts and descriptor guards, not metrology."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts import monotonic_direct as mono
from scripts.calibration_direct import direct_summary
from scripts.validate_contracts import validate_document
from tests.test_calibration_direct import example


def data():
    clients,physical,legacy,options=example()
    identity=dict(clock_source=mono.CLOCK_SOURCE,clock_module='k6/x/arrclock_spike',go_version='go1.27.2',epoch_id='a'*32)
    summary={k:v for k,v in legacy.items() if k!='k6_version'}|dict(kind='monotonic_generator_summary',**identity)
    anchor=dict(schema_version=1,protocol_version=2,kind='producer_monotonic_anchor',run_id=legacy['run_id'],
        scenario='work',iteration_index=0,scenario_start_ns=100,observed_ns=200,**identity)
    return clients,physical,summary,anchor,options


def stream(clients,summary,anchor):
    values=['ARR_MONO_ANCHOR '+json.dumps(anchor)]+['ARR_EVENT '+json.dumps(c) for c in clients]
    raw=''.join(json.dumps(dict(level='info',source='console',msg=msg))+'\n' for msg in values)
    return (raw+'ARR_MONO_SUMMARY '+json.dumps(summary)+'\n').encode()


def descriptor(root):
    binary=root/'k6-clock';binary.write_bytes(b'\x7fELF'+b'synthetic functional fixture')
    value=dict(kind='k6_monotonic_module_feasibility',schema_version=1,status='feasibility_observed',cleanup_verified=True,
        base_k6_commit=mono.PIN,stock_release_archive=False,go_version='go version go1.27.2 linux/amd64',
        custom_binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),reported_version='custom\n k6/x/arrclock_spike [js]\n')
    for k in ('native','docker'):value[k]=dict(vus=4,readings=4000,common_epoch_verified=True,scenario_start_has_monotonic=True)
    (root/'report.json').write_text(json.dumps(value));return binary


class MonotonicDirectTests(unittest.TestCase):
    def test_new_wire_source_and_shared_cohort_arithmetic(self):
        clients,physical,summary,anchor,options=data()
        validate_document('producer-monotonic-anchor',anchor);validate_document('monotonic-generator-summary',summary)
        self.assertEqual(mono.parse_stream(stream(clients,summary,anchor)),(clients,summary,anchor))
        result=direct_summary(clients,physical,summary,**options,clock_source=mono.CLOCK_SOURCE)
        self.assertTrue(result['quality_verified']);self.assertFalse(result['precision_verified'])
        self.assertIsNone(result['native_error_bound_ns']);self.assertNotIn('k6_version',summary)
        with self.assertRaises(ValueError):validate_document('generator-summary',summary)

    def test_source_order_identity_missing_and_legacy_rejected(self):
        for name in ['foreign_client','epoch','backwards','unsafe','duplicate','missing','late','legacy','mixed_version','error']:
            clients,_,summary,anchor,_=deepcopy(data());raw=None
            if name=='foreign_client':clients[0]['run_id']='other'
            elif name=='epoch':summary['epoch_id']='b'*32
            elif name=='backwards':anchor['observed_ns']=99
            elif name=='unsafe':anchor['scenario_start_ns']=2**53
            elif name=='duplicate':clients+=deepcopy(clients)
            elif name=='mixed_version':summary['k6_version']='2.3.0'
            elif name=='missing':raw=b''
            elif name=='late':raw=stream(clients,summary,anchor).split(b'\n',1)[1]
            elif name=='legacy':raw=b'ARR_ANCHOR {}\n'+stream(clients,summary,anchor)
            elif name=='error':raw=b'{"level":"error","msg":"clock failure"}\n'+stream(clients,summary,anchor)
            with self.subTest(name=name),self.assertRaises(ValueError):mono.parse_stream(stream(clients,summary,anchor) if raw is None else raw)

    def test_binary_reference_readonly_mount_and_late_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);binary=descriptor(root);ref=mono.descriptor(binary)
            self.assertFalse(ref['source_verified']);self.assertEqual(ref['clock_source'],mono.CLOCK_SOURCE)
            override=mono.generator_override(ref)
            self.assertEqual(override['entrypoint'],['/arr-k6']);self.assertTrue(override['volumes'][0]['read_only'])
            self.assertEqual(override['command'][-1],'/work/load/monotonic-workload.mjs')
            mono.recheck(ref);binary.write_bytes(binary.read_bytes()+b'mutation')
            with self.assertRaises(ValueError):mono.recheck(ref)

    def test_bound_stream_is_explicit_and_does_not_relax_direct_reader(self):
        clients,_,summary,anchor,_=data()
        anchor['kind']='producer_monotonic_bound_anchor'
        anchor['clock_probes']=[dict(probe_id=f'p{i}',sent_source_ns=10+i*10,received_source_ns=15+i*10) for i in range(3)]
        raw=stream(clients,summary,anchor).replace(b'ARR_MONO_ANCHOR ',b'ARR_MONO_BOUND_ANCHOR ')
        self.assertEqual(mono.parse_stream(raw,bound=True),(clients,summary,anchor))
        with self.assertRaises(ValueError):mono.parse_stream(raw)
        with self.assertRaises(ValueError):mono.parse_stream(raw,bound='true')
        anchor['clock_probes'][2]['sent_source_ns']=1
        with self.assertRaises(ValueError):mono.parse_stream(stream(clients,summary,anchor).replace(b'ARR_MONO_ANCHOR ',b'ARR_MONO_BOUND_ANCHOR '),bound=True)

    def test_wrong_descriptor_unsupported_stock_and_missing_fixture(self):
        for name in ('sha','stock','base','fixture','go','version'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as temp:
                root=Path(temp);binary=descriptor(root);p=root/'report.json';value=json.loads(p.read_text())
                if name=='sha':value['custom_binary_sha256']='0'*64
                elif name=='stock':value['stock_release_archive']=True
                elif name=='base':value['base_k6_commit']='0'*40
                elif name=='fixture':value['docker']['common_epoch_verified']=False
                elif name=='go':value['go_version']='go version go1.26.8 linux/amd64'
                elif name=='version':value['reported_version']='k6 v2.3.0 official'
                p.write_text(json.dumps(value))
                with self.assertRaises(ValueError):mono.descriptor(binary)


if __name__=='__main__':unittest.main()
