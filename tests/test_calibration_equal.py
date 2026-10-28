"""Synthetic equal-target accounting/resource/failure contracts, not capacity data."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import calibration_equal as ce
from scripts import calibration_direct as cd
from tests.test_monotonic_direct import data


def fixture():
    clients,physical,summary,_,options=data();base=clients[0];rows=[];streams={}
    for index,replica in enumerate(ce.REPLICAS):
        key=f"{base['run_id']}:{index}"
        rows.append(base|dict(request_id=key,work_index=index,replica_id=replica))
        values=deepcopy(physical)
        for row in values:row['replica_id']=replica
        values[1]['request_id']=key;streams[replica]=values
    summary.update(planned=4,actual=4,terminal=4,iterations=4,achieved_rate_rps=.2)
    return rows,streams,summary,dict(run_id=base['run_id'],warmup=0,seconds=20)


def args():
    return Namespace(replica='replica-1',rate=40,seconds=10,warmup=0,vus=8,seed=1001,replica_cpus='0-3',generator_cpus='8-11',
        equal_direct=True,replica_cpu_quota=0,generator_cpu_quota=0,generator_gomaxprocs=4,
        monotonic_k6_binary='synthetic',target_mode='replica',observe_generator=False)


class EqualCalibrationTests(unittest.TestCase):
    def test_independent_schedule_checker_keeps_bounds_and_detects_changed_phases(self):
        from tests.equal_direct_check import check_schedule
        for connection,warmup in ((None,0),(None,90),(12,30),(12,90),(12,110),(40,110)):
            values=dict(rate=40,seconds=10,warmup=warmup,connection_rate=connection)
            plan=cd.build_load_schedule(**values);check_schedule(plan,values)
            altered=deepcopy(plan);altered['stages'][-1]['duration_ms']+=1000
            with self.assertRaises(AssertionError):check_schedule(altered,values)
        for values in (dict(rate=40,seconds=10,warmup=111,connection_rate=12),
                dict(rate=40,seconds=10,warmup=110),dict(rate=1701,seconds=20,warmup=110,connection_rate=1000),
                dict(rate=40,seconds=10,warmup=110.0,connection_rate=12),
                dict(rate=40,seconds=10,warmup=110,connection_rate=True)):
            with self.subTest(values=values),self.assertRaises(AssertionError):check_schedule({},values)

    def test_captured_inputs_recheck_actual_paths_and_reject_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);out=root/'output';out.mkdir();(root/'input.txt').write_bytes(b'original')
            with patch.object(ce.cf,'ROOT',root),patch.object(ce,'SOURCES',('input.txt',)):
                entries=ce.capture_sources(out);ce.recheck_sources(entries)
                self.assertEqual((out/entries[0]['snapshot']).read_bytes(),b'original')
                (root/'input.txt').write_bytes(b'changed')
                with self.assertRaises(ValueError):ce.recheck_sources(entries)

    def test_global_and_target_cohorts_and_no_fabricated_summaries(self):
        rows,streams,summary,options=fixture();result=ce.equal_summary(rows,streams,summary,**options)
        self.assertTrue(result['quality_verified']);self.assertEqual(result['measurement']['counts']['success'],4)
        self.assertEqual([v['actual_count'] for v in result['per_target'].values()],[1]*4)
        self.assertEqual([v['measurement']['counts']['sent'] for v in result['per_target'].values()],[1]*4)
        self.assertNotIn('generator_summary',result['per_target']['replica-1'])
        self.assertIsNone(result['provisional_C_ref_rps']);self.assertFalse(result['precision_verified'])

    def test_missing_foreign_duplicate_misrouted_or_unclosed_data_rejected(self):
        def run(change):
            rows,streams,summary,options=fixture();change(rows,streams,summary)
            with self.assertRaises(ValueError):ce.equal_summary(rows,streams,summary,**options)
        for change in [lambda c,p,s:p.pop('replica-4'),lambda c,p,s:c[1].update(replica_id='replica-1'),
            lambda c,p,s:p['replica-2'][1].update(request_id=c[0]['request_id']),
            lambda c,p,s:c[1].update(request_id=c[0]['request_id'],work_index=0),
            lambda c,p,s:c[1].update(request_id='foreign:1'),lambda c,p,s:s.update(actual=3),
            lambda c,p,s:c[3].update(work_index=7,request_id=c[3]['run_id']+':7')]:run(change)

    def test_transport_outcome_without_physical_is_retained_and_drops_disqualify(self):
        rows,streams,summary,options=fixture()
        rows[-1].update(status=None,outcome='transport_error',error_code='transport_error',replica_id=None)
        streams['replica-4']=[streams['replica-4'][0],streams['replica-4'][-1]|dict(terminal_count=0)]
        result=ce.equal_summary(rows,streams,summary,**options)
        self.assertTrue(result['quality_verified']);self.assertEqual(result['clients_without_physical'],1)
        self.assertEqual(result['measurement']['counts']['error'],1)
        summary.update(planned=5,dropped_iterations=1)
        self.assertFalse(ce.equal_summary(rows,streams,summary,**options)['quality_verified'])

    def test_resource_readback_checks_quota_pool_and_gomaxprocs(self):
        containers=[]
        for replica in ce.REPLICAS:
            containers.append(dict(Config=dict(Labels={'com.docker.compose.service':replica},Env=['GOMAXPROCS=1']),
                HostConfig=dict(CpusetCpus='0-3',Memory=512<<20,NanoCpus=0,CpuQuota=0,CpuPeriod=0)))
        ce.verify_settings(containers,args())
        for field,value in [('NanoCpus',10**9),('CpuQuota',100000),('CpusetCpus','0'),('Memory',1)]:
            invalid=deepcopy(containers);invalid[0]['HostConfig'][field]=value
            with self.assertRaises(ValueError):ce.verify_settings(invalid,args())
        invalid=deepcopy(containers);invalid[0]['Config']['Env'].append('GOMAXPROCS=4')
        with self.assertRaises(ValueError):ce.verify_settings(invalid,args())
        with self.assertRaises(ValueError):ce.verify_settings(containers[:3],args())
        with self.assertRaises(ValueError):ce.verify_settings(containers,args(),generator=True)

    def test_zero_quota_is_explicit_and_single_target_defaults_keep_their_guards(self):
        values=dict(replica='replica-1',rate=40,seconds=10,warmup=0,vus=8,seed=1001,replica_cpus='0-3',generator_cpus='8-11',ncpu=12,generator_cpu_quota=0)
        with self.assertRaises(ValueError):cd.validate_inputs(**values)
        cd.validate_inputs(**values,allow_unlimited_cpu=True)
        for invalid in [True,-1,5]:
            with self.assertRaises(ValueError):cd.validate_inputs(**(values|dict(generator_cpu_quota=invalid)),allow_unlimited_cpu=True)
        with self.assertRaises(ValueError):cd.validate_inputs(**values,allow_unlimited_cpu=1)

    def test_partial_start_and_interrupt_retain_raw_and_cleanup(self):
        plan=(ce.cf.ROOT/'load/functional-plan.json').read_bytes()
        for interrupted in [False,True]:
            with self.subTest(interrupted=interrupted),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'load').mkdir();(root/'load/functional-plan.json').write_bytes(plan)
                containers=[dict(Id=replica,Config=dict(Labels={'com.docker.compose.service':replica}),State=dict(ExitCode=0)) for replica in ce.REPLICAS[:2]]
                def readonly(command,*a,**kw):
                    return subprocess.CompletedProcess(command,0,b'{"NCPU":12}' if command[:2]==['docker','info'] else b'a'*40 if 'rev-parse' in command else b'',b'')
                def process(command,**kw):
                    if 'up' in command and interrupted:raise KeyboardInterrupt('synthetic stop')
                    return subprocess.CompletedProcess(command,1 if 'up' in command else 0,b'{"partial":"boot bytes"}\n' if 'logs' in command else b'partial start',b'original stderr')
                with patch.object(ce.cf,'ROOT',root),patch.object(ce.cf,'command',side_effect=readonly),\
                    patch.object(ce.cf,'image_environment',return_value=({},{})),patch.object(ce,'capture_sources',return_value=[]),\
                    patch.object(ce.cf,'inspect_project',side_effect=[[],containers,containers]),patch.object(ce.cf,'cleanup') as cleanup,\
                    patch('scripts.monotonic_direct.descriptor',return_value=dict(path='synthetic',clock_source=ce.CLOCK_SOURCE)),\
                    patch('scripts.monotonic_direct.recheck'),patch.object(cd.subprocess,'run',side_effect=process):
                    with self.assertRaises(KeyboardInterrupt if interrupted else ValueError):cd.run(args())
                    cleanup.assert_called_once()
                    directory=next((root/'experiment-data/calibration').iterdir())
                    report=json.loads((directory/'report.json').read_text());self.assertEqual(report['status'],'failed')
                    self.assertTrue(report['cleanup_verified']);self.assertTrue((directory/'SHA256SUMS').is_file())
                    for replica in ce.REPLICAS[:2]:self.assertEqual((directory/(replica+'.stdout')).read_bytes(),b'{"partial":"boot bytes"}\n')


if __name__=='__main__':unittest.main()
