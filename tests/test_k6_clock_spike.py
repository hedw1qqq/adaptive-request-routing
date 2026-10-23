"""Clock-tool evidence parsing and failed-build retention; no precision claims."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch,Mock

from scripts import build_k6_clock_spike as tool


def rows():
    common=dict(kind='arrclock_feasibility_custom',research_results=False,accuracy_verified=False,
        go_version='go1.27.2',epoch_id='a'*32,epoch_has_monotonic=True)
    setup=common|dict(scenario_present=False,scenario_has_monotonic=False,scenario_access_rejected=True,now_ns=100)
    vus=[common|dict(vu=i,scenario_present=True,scenario_has_monotonic=True,scenario_origin_ns=200,
        terminal_ns=2000,readings=1000,minimum_delta_ns=1,backwards_js_wall_fixture=True) for i in range(1,5)]
    return setup,vus


def encode(setup,vus):
    values=[('CLOCK_SPIKE_SETUP ',setup)]+[('CLOCK_SPIKE_VU ',v) for v in vus]
    return ''.join(json.dumps(dict(level='info',source='console',msg=prefix+json.dumps(value)))+'\n' for prefix,value in values).encode()


class ClockSpikeTests(unittest.TestCase):
    def test_complete_fixture_proves_functional_coverage_only(self):
        setup,vus=rows();raw=encode(setup,list(reversed(vus)))
        result=tool.verify_stream(raw)
        self.assertEqual(result['vus'],4);self.assertEqual(result['readings'],4000)
        self.assertFalse(result['accuracy_verified']);self.assertEqual(result['minimum_observed_delta_ns'],1)

    def test_missing_unsafe_foreign_and_unproven_clock_rejected(self):
        for name in ['missing','duplicate_vu','epoch','origin','unsafe','bool_ns','lost_mono','wrong_go','scientific','reads','setup_accepted']:
            setup,vus=deepcopy(rows())
            if name=='missing':vus.pop()
            elif name=='duplicate_vu':vus[1]['vu']=1
            elif name=='epoch':vus[0]['epoch_id']='b'*32
            elif name=='origin':vus[0]['scenario_origin_ns']=201
            elif name=='unsafe':vus[0]['terminal_ns']=2**53
            elif name=='bool_ns':vus[0]['minimum_delta_ns']=False
            elif name=='lost_mono':vus[0]['scenario_has_monotonic']=False
            elif name=='wrong_go':vus[0]['go_version']='go1.26.8'
            elif name=='scientific':vus[0]['accuracy_verified']=True
            elif name=='reads':vus[0]['readings']=999
            elif name=='setup_accepted':setup['scenario_access_rejected']=False
            with self.subTest(name=name),self.assertRaises(ValueError):tool.verify_stream(encode(setup,vus))

    def test_errors_order_and_duplicate_json_keys_rejected(self):
        setup,vus=rows();raw=encode(setup,vus);lines=raw.splitlines(keepends=True)
        for bad in [b'{"level":"error","msg":"failure"}\n'+raw,b''.join(lines[1:]+lines[:1]),
                raw.replace(b'"source": "console"',b'"source": "other"',1),
                raw.replace(b'"level": "info"',b'"level": "info", "level": "info"',1)]:
            with self.assertRaises(ValueError):tool.verify_stream(bad)

    def test_output_and_platform_checks_precede_sdk_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);out=root/'experiment-data/out';out.mkdir(parents=True)
            with patch.object(tool,'ROOT',root),patch.object(tool.sys,'platform','linux'),patch.object(tool,'validate_sdk') as validate:
                with self.assertRaises(ValueError):tool.run(root/'sdk',out,'go')
                validate.assert_not_called()
            with patch.object(tool,'ROOT',root),patch.object(tool.sys,'platform','win32'),patch.object(tool,'validate_sdk') as validate:
                with self.assertRaisesRegex(ValueError,'WSL'):tool.run(root/'sdk',root/'experiment-data/fresh','go')
                validate.assert_not_called()

    def test_failed_build_preserves_streams_report_and_checksums(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);sdk=root/'sdk';sdk.mkdir();out=root/'experiment-data/failed'
            for name in ['go.mod','go.sum','vendor/modules.txt','js/modules/modules.go','lib/executor/helpers.go','lib/executor/ramping_arrival_rate.go']:
                p=sdk/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('synthetic SDK fixture\n')
            with patch.object(tool,'ROOT',root),patch.object(tool.sys,'platform','linux'),patch.object(tool,'validate_sdk'),\
                 patch.object(tool.subprocess,'check_output',return_value=b'go version go1.27.2 linux/amd64\n'),\
                 patch.object(tool,'owned_command',return_value=subprocess.CompletedProcess([],1,b'partial unit output',b'compiler diagnostic')):
                result=tool.run(sdk,out,'go')
            self.assertEqual(result['status'],'failed');self.assertIn('unit-test exit 1',result['failure'])
            self.assertEqual((out/'unit-test.stderr').read_bytes(),b'compiler diagnostic')
            self.assertEqual((out/'unit-test.stdout').read_bytes(),b'partial unit output')
            self.assertFalse(result['source_verified']);self.assertFalse(result['accuracy_verified'])
            self.assertIsNone(result['native_error_bound_ns'])
            for line in (out/'SHA256SUMS').read_text().splitlines():
                sha,name=line.split('  ',1);self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),sha)

    def test_foreign_sdk_overlay_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            sdk=Path(temp);(sdk/'vendor').mkdir();(sdk/'vendor/modules.txt').write_text('fixture')
            (sdk/'go.mod').write_text('module go.k6.io/k6/v2\n');foreign=sdk/tool.OVERLAYS[0];foreign.write_text('someone else')
            answers=[str(sdk).encode(),tool.PIN.encode(),b'',(tool.OVERLAYS[0]+'\n').encode()]
            with patch.object(tool.subprocess,'check_output',side_effect=answers):
                with self.assertRaisesRegex(ValueError,'foreign SDK overlay'):tool.validate_sdk(sdk)
            self.assertEqual(foreign.read_text(),'someone else')

    @unittest.skipUnless(sys.platform=='linux','owned POSIX process groups are Linux-only')
    def test_timeout_kills_and_joins_owned_group_before_returning_full_streams(self):
        process=Mock(pid=123,returncode=-9)
        process.communicate.side_effect=[subprocess.TimeoutExpired(['test'],1,output=b'part'),(b'complete partial stdout',b'final stderr')]
        with patch.object(tool.subprocess,'Popen',return_value=process) as start,patch.object(tool.os,'killpg') as kill:
            with self.assertRaises(subprocess.TimeoutExpired) as caught:tool.owned_command(['test'],cwd='.',env={},timeout=1)
            kill.assert_called_once_with(123,tool.signal.SIGKILL)
            self.assertTrue(start.call_args.kwargs['start_new_session'])
            self.assertEqual(process.communicate.call_count,2)
            self.assertEqual(caught.exception.stdout,b'complete partial stdout')
            self.assertEqual(caught.exception.stderr,b'final stderr')


if __name__=='__main__':unittest.main()
