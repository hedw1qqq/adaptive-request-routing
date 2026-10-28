"""Direct calibration arithmetic and bounds, not measured capacity."""
from argparse import Namespace
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import tempfile
import unittest
from unittest.mock import patch

from scripts.calibration_direct import validate_inputs,direct_summary,capture,capture_generator,replica_command,write_manifest,run,build_load_schedule
from tests.test_verify_run import fixture
from scripts.validate_contracts import validate_document


def inputs():
    return dict(replica='replica-1',rate=200,seconds=20,warmup=10,vus=32,seed=1001,replica_cpus='0',generator_cpus='8-11')


def example():
    clients,_,physical=fixture();run_id=clients[0]['run_id']
    summary=dict(schema_version=1,protocol_version=2,run_id=run_id,planned=1,actual=1,terminal=1,
        dropped_iterations=0,iterations=1,preallocated_vus=1,max_vus=1,achieved_rate_rps=.05,k6_version='2.3.0')
    return clients,physical['replica-1'],summary,dict(run_id=run_id,replica='replica-1',warmup=0,seconds=20)


class DirectCalibrationTests(unittest.TestCase):
    def test_manifest_failure_leaves_failed_unsealed_report_and_original_raw(self):
        from scripts.calibration_direct import finalize_report
        from scripts.artifact_retention import RetentionError
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'client-events.jsonl').write_bytes(b'original raw\n')
            report=dict(status='observed',failure_reason=None,quality_verified=True,research_results=False)
            failure=RetentionError('artifact byte budget exceeded')
            with patch('scripts.calibration_direct.write_manifest',side_effect=failure):
                with self.assertRaises(RetentionError) as caught:finalize_report(root,report)
            self.assertIs(caught.exception,failure)
            saved=json.loads((root/'report.json').read_text())
            self.assertEqual(saved['status'],'failed');self.assertFalse(saved['quality_verified'])
            self.assertIn('artifact byte budget exceeded',saved['retention_error'])
            self.assertEqual((root/'client-events.jsonl').read_bytes(),b'original raw\n')
            self.assertFalse((root/'manifest.json').exists());self.assertFalse((root/'SHA256SUMS').exists())
            before=(root/'report.json').read_bytes()
            with self.assertRaises(FileExistsError):finalize_report(root,dict(status='observed'))
            self.assertEqual((root/'report.json').read_bytes(),before)

    def test_manifest_actual_small_file_budget_boundary(self):
        for bound,success in ((8,True),(7,False)):
            with self.subTest(bound=bound),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'a.txt').write_bytes(b'12345');(root/'b.txt').write_bytes(b'678')
                if success:
                    write_manifest(root,max_bytes=bound)
                    self.assertEqual(json.loads((root/'manifest.json').read_text())['total_bytes'],8)
                else:
                    with self.assertRaises(ValueError):write_manifest(root,max_bytes=bound)
                    self.assertFalse((root/'manifest.json').exists())
                self.assertEqual((root/'a.txt').read_bytes(),b'12345')
        for bound in (False,0,-1,512*(1<<20)+1):
            with self.subTest(bound=bound),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                with self.assertRaises(ValueError):write_manifest(root,max_bytes=bound)
                self.assertEqual(list(root.iterdir()),[])

    def test_real_finalization_budget_failure_and_prior_reason_are_retained(self):
        from scripts.calibration_direct import finalize_report
        from scripts.artifact_retention import RetentionError
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'raw.txt').write_bytes(b'12345')
            report=dict(status='failed',failure_reason='original execution failure',quality_verified=True)
            with self.assertRaises(RetentionError):finalize_report(root,report,max_bytes=4)
            saved=json.loads((root/'report.json').read_text())
            self.assertEqual(saved['failure_reason'],'original execution failure')
            self.assertIn('artifact byte budget exceeded',saved['retention_error'])
            self.assertFalse(saved['quality_verified']);self.assertEqual((root/'raw.txt').read_bytes(),b'12345')
            self.assertFalse((root/'manifest.json').exists())
            self.assertFalse(list(root.glob('failed-report-*.tmp')))

    def test_finalization_and_diagnostic_write_errors_are_both_exposed(self):
        from scripts.calibration_direct import finalize_report
        from scripts.artifact_retention import RetentionError
        from scripts.compose_functional import write_json
        with tempfile.TemporaryDirectory() as tmp:
            failure=RetentionError('manifest limit');secondary=OSError('diagnostic write failed')
            def write(path,value):
                if path.name.startswith('failed-report-'):raise secondary
                return write_json(path,value)
            with patch('scripts.calibration_direct.write_manifest',side_effect=failure),\
                patch('scripts.calibration_direct.cf.write_json',side_effect=write):
                with self.assertRaises(BaseExceptionGroup) as caught:
                    finalize_report(Path(tmp),dict(status='observed'))
            self.assertEqual(caught.exception.exceptions,(failure,secondary))

    def test_explicit_artifact_budget_is_bounded_before_docker_or_creation(self):
        from scripts.calibration_direct import artifact_budget_bytes
        self.assertEqual(artifact_budget_bytes(256),256<<20);self.assertEqual(artifact_budget_bytes(512),512<<20)
        for value in (False,0,255,511,513,256.0,'512'):
            with self.subTest(value=value),patch('scripts.calibration_direct.cf.command') as invoke:
                with self.assertRaises(ValueError):run(Namespace(**(inputs()|dict(artifact_budget_mib=value))))
                invoke.assert_not_called()

    def test_longer_staged_warmup_keeps_legacy_and_event_bounds(self):
        for rate,planned in ((1500,178500),(1550,184000)):
            with self.subTest(rate=rate):
                schedule=build_load_schedule(rate,30,110,450)
                self.assertEqual(schedule,dict(start_rate_rps=450,stages=[
                    dict(duration_ms=30000,target_rate_rps=450),dict(duration_ms=0,target_rate_rps=rate),
                    dict(duration_ms=110000,target_rate_rps=rate)]))
                self.assertEqual(sum(s['duration_ms']*s['target_rate_rps'] for s in schedule['stages'])//1000,planned)
                validate_inputs(**(inputs()|dict(rate=rate,seconds=30,warmup=110)),ncpu=12,connection_rate=450)
        self.assertEqual(build_load_schedule(1,10,90)['stages'],[dict(duration_ms=100000,target_rate_rps=1)])
        for warmup in (91,110):
            with self.subTest(legacy=warmup),self.assertRaises(ValueError):build_load_schedule(1,10,warmup)
        for warmup in (111,120,False,110.0,'110'):
            with self.subTest(staged=warmup),self.assertRaises(ValueError):build_load_schedule(40,10,warmup,12)
        exact=build_load_schedule(1700,20,110,1000)
        self.assertEqual(sum(s['duration_ms']*s['target_rate_rps'] for s in exact['stages'])//1000,200000)
        with self.assertRaises(ValueError):build_load_schedule(1701,20,110,1000)

    def test_optional_connection_stage_preserves_measurement_origin_and_legacy_budget(self):
        self.assertEqual(build_load_schedule(200,20,10),dict(start_rate_rps=200,
            stages=[dict(duration_ms=30000,target_rate_rps=200)]))
        for rate,planned in ((1500,148500),(1550,153000)):
            value=build_load_schedule(rate,30,90,450)
            self.assertEqual(value,dict(start_rate_rps=450,stages=[
                dict(duration_ms=30000,target_rate_rps=450),dict(duration_ms=0,target_rate_rps=rate),
                dict(duration_ms=90000,target_rate_rps=rate)]))
            self.assertEqual(sum(s['duration_ms'] for s in value['stages']),120000)
            self.assertEqual(sum(s['duration_ms']*s['target_rate_rps'] for s in value['stages'])//1000,planned)
            base=json.loads((Path(__file__).resolve().parents[1]/'load/functional-plan.json').read_text('utf-8'))
            validate_document('load-plan',base|value)
            validate_inputs(**(inputs()|dict(rate=rate,seconds=30,warmup=90)),ncpu=12,connection_rate=450)
            with self.assertRaises(ValueError):build_load_schedule(rate,30,90)
        self.assertEqual(build_load_schedule(40,10,30,40),dict(start_rate_rps=40,
            stages=[dict(duration_ms=30000,target_rate_rps=40),dict(duration_ms=10000,target_rate_rps=40)]))

    def test_connection_stage_rejects_invalid_rates_phases_and_larger_budget(self):
        for rate in (False,0,-1,41,12.5,'12'):
            with self.subTest(rate=rate),self.assertRaises(ValueError):build_load_schedule(40,10,30,rate)
        with self.assertRaises(ValueError):build_load_schedule(40,10,29,12)
        with self.assertRaises(ValueError):build_load_schedule(4000,120,90,1000)
        with self.assertRaises(ValueError):validate_inputs(**(inputs()|dict(warmup=29)),ncpu=12,connection_rate=60)

    def test_fast_profile_is_explicit_and_legacy_summary_remains_compatible(self):
        normal=replica_command('replica-1','r',1001,'replica');fast=replica_command('replica-1','r',1001,'fast')
        self.assertEqual([x.replace('10ms','1ns') for x in normal],fast)
        for mode in ['replica','fast']:validate_inputs(**inputs(),ncpu=12,target_mode=mode,observe_generator=True)
        with self.assertRaises(ValueError):validate_inputs(**inputs(),ncpu=12,target_mode='noop')
        with self.assertRaises(ValueError):validate_inputs(**inputs(),ncpu=12,observe_generator=1)
        validate_inputs(**inputs(),ncpu=12,generator_cpu_quota=4)
        for quota in [True,0,5,2.5]:
            with self.assertRaises(ValueError):validate_inputs(**inputs(),ncpu=12,generator_cpu_quota=quota)
        with self.assertRaises(ValueError):validate_inputs(**(inputs()|dict(generator_cpus='8')),ncpu=12,generator_cpu_quota=2)
        c,p,s,options=example();legacy=direct_summary(c,p,s,**options)
        self.assertNotIn('replica_queue',legacy)
        spans=direct_summary(c,p,s,**options,include_spans=True)
        self.assertEqual(spans['replica_queue']['p99_ns'],1);self.assertEqual(spans['replica_service']['p99_ns'],1)
        self.assertIsNone(direct_summary(c,p[:-1],s,**options,include_spans=True)['replica_queue']['p99_ns'])

    def test_generator_observer_is_joined_and_does_not_mask_generator_failure(self):
        for fail in [False,True]:
            with self.subTest(fail=fail),tempfile.TemporaryDirectory() as tmp:
                seen=threading.Event();root=Path(tmp)
                def stats(args,**kwargs):
                    self.assertEqual(args[:2],['docker','stats']);seen.set()
                    return subprocess.CompletedProcess(args,0,b'{"Name":"owned-generator","CPUPerc":"12.5%","MemUsage":"1MiB / 2GiB"}\n',b'')
                def generator(*args,**kwargs):
                    self.assertTrue(seen.wait(1))
                    if fail:raise ValueError('original generator failure')
                    return b'original stdout'
                with patch('scripts.calibration_direct.subprocess.run',side_effect=stats),patch('scripts.calibration_direct.capture',side_effect=generator):
                    if fail:
                        with self.assertRaisesRegex(ValueError,'original generator failure'):capture_generator([],{},root,'owned-generator',10,observe=True)
                    else:self.assertEqual(capture_generator([],{},root,'owned-generator',10,observe=True),b'original stdout')
                rows=[json.loads(line) for line in (root/'generator-docker-stats.jsonl').read_text().splitlines()]
                self.assertGreaterEqual(len(rows),1);self.assertEqual(rows[0]['status'],'observed')
                self.assertFalse(rows[0]['resource_verified']);self.assertIn('not process RSS',rows[0]['memory_interpretation'])
                self.assertFalse(any(t.name=='direct-generator-stats' for t in threading.enumerate()))

    def test_optional_observer_timeout_and_failure_are_not_successful_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch('scripts.calibration_direct.capture',return_value=b'raw'),patch('scripts.calibration_direct.subprocess.run') as invoke:
                self.assertEqual(capture_generator([],{},root,'owned-generator',10,observe=False),b'raw');invoke.assert_not_called()
            seen=threading.Event()
            def timeout(*args,**kwargs):seen.set();raise subprocess.TimeoutExpired(['docker'],4)
            def generator(*args,**kwargs):self.assertTrue(seen.wait(1));return b'raw'
            with patch('scripts.calibration_direct.subprocess.run',side_effect=timeout),patch('scripts.calibration_direct.capture',side_effect=generator):
                capture_generator([],{},root,'owned-generator',10,observe=True)
            row=json.loads((root/'generator-docker-stats.jsonl').read_text().splitlines()[0])
            self.assertEqual(row['status'],'unavailable');self.assertFalse(row['resource_verified'])

    def test_observer_file_failure_preserves_primary_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'generator-docker-stats.jsonl').write_bytes(b'existing raw')
            with patch('scripts.calibration_direct.capture',side_effect=ValueError('primary generator failure')):
                with self.assertRaisesRegex(ValueError,'primary generator failure'):
                    capture_generator([],{},root,'owned-generator',10,observe=True)
            self.assertEqual((root/'generator-docker-stats.jsonl').read_bytes(),b'existing raw')
            errors=json.loads((root/'generator-observer-errors.json').read_text())
            self.assertIn('FileExistsError',str(errors))
            self.assertFalse(any(t.name=='direct-generator-stats' for t in threading.enumerate()))

    def test_bounds_and_nonoverlapping_guest_resources_before_creation(self):
        validate_inputs(**inputs(),ncpu=12)
        for key,value in [('replica','router'),('rate',True),('rate',0),('rate',4001),('seconds',0),('warmup',91),
                ('vus',0),('vus',2049),('seed',-1),('seed',2**64),('replica_cpus','8'),('generator_cpus','0,1'),
                ('generator_cpus','12'),('generator_cpus','1-0'),('generator_cpus','1,1'),('generator_cpus','1;echo'),
                ('generator_cpus','0-1000000')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):validate_inputs(**(inputs()|{key:value}),ncpu=12)
        with self.assertRaises(ValueError):validate_inputs(**(inputs()|dict(rate=4000,seconds=120)),ncpu=12)
        with tempfile.TemporaryDirectory() as tmp,patch('scripts.calibration_direct.cf.ROOT',Path(tmp)),patch('scripts.calibration_direct.cf.command') as invoke:
            invoke.return_value.stdout=b'{"NCPU":12}'
            with self.assertRaises(ValueError):run(Namespace(**(inputs()|dict(rate=0))))
            self.assertEqual(list(Path(tmp).iterdir()),[])
            self.assertEqual(invoke.call_count,1)

    def test_known_cohort_and_same_clock_physical_inputs(self):
        c,p,s,options=example();before=deepcopy((c,p,s))
        result=direct_summary(c,p,s,**options)
        self.assertEqual((c,p,s),before);self.assertTrue(result['quality_verified'])
        self.assertEqual(result['measurement']['counts']['sent'],1)
        self.assertEqual(result['measurement']['cohort_goodput_rps'],.05)
        self.assertEqual(result['measurement']['full_call_success']['p99_ns'],c[0]['full_call_duration_ns'])
        self.assertIsNone(result['provisional_C_ref_rps']);self.assertIsNone(result['native_error_bound_ns'])
        self.assertFalse(result['research_results']);self.assertFalse(result['precision_verified'])
        self.assertEqual(result['clients_without_physical'],0)
        result=direct_summary(c,p,s,**(options|dict(warmup=10)))
        self.assertEqual(result['measurement']['counts']['sent'],0)
        self.assertIsNone(result['measurement']['full_call_success']['p99_ns'])

    def test_drops_unknown_tail_and_identity_contradictions(self):
        c,p,s,options=example()
        self.assertFalse(direct_summary(c,p[:-1],s,**options)['quality_verified'])
        self.assertFalse(direct_summary(c,p,s|dict(planned=2,dropped_iterations=1),**options)['quality_verified'])
        for alter in ('foreign_client','foreign_summary','missing_physical','extra_physical','duplicate_client','unclosed','physical_class'):
            cc,pp,ss=deepcopy((c,p,s))
            if alter=='foreign_client':cc[0]['run_id']='other'
            if alter=='foreign_summary':ss['run_id']='other'
            if alter=='missing_physical':pp=[pp[0],pp[-1]|dict(terminal_count=0)]
            if alter=='extra_physical':pp[1]['request_id']='other:0'
            if alter=='duplicate_client':cc+=deepcopy(cc);ss.update(planned=2,actual=2,terminal=2,iterations=2)
            if alter=='unclosed':ss['terminal']=0
            if alter=='physical_class':pp[1]['work_class']='long'
            with self.subTest(alter=alter),self.assertRaises(ValueError):direct_summary(cc,pp,ss,**options)

    def test_failed_command_and_timeout_retain_original_streams(self):
        with tempfile.TemporaryDirectory() as tmp,patch('scripts.calibration_direct.subprocess.run') as invoke:
            root=Path(tmp)
            invoke.return_value=subprocess.CompletedProcess(['docker'],1,b'partial raw',b'failed')
            with self.assertRaises(ValueError):capture(['docker'],{},root,'failure',1)
            self.assertEqual((root/'failure.stdout').read_bytes(),b'partial raw')
            invoke.side_effect=subprocess.TimeoutExpired(['docker'],1,output=b'partial timeout',stderr=b'context')
            with self.assertRaises(subprocess.TimeoutExpired):capture(['docker'],{},root,'timeout',1)
            self.assertEqual((root/'timeout.stdout').read_bytes(),b'partial timeout')
            write_manifest(root)
            for line in (root/'SHA256SUMS').read_text().splitlines():
                sha,name=line.split('  ',1);self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),sha)
            manifest=json.loads((root/'manifest.json').read_text());self.assertFalse(manifest['independent_backup'])
            with self.assertRaises(FileExistsError):write_manifest(root)

    def test_overload_is_an_outcome_but_missing_server_rejection_is_contradiction(self):
        c,p,s,options=example()
        c[0].update(status=503,outcome='queue_full',error_code='queue_full')
        p[1].update(outcome='queue_full',start_offset_ns=None,queue_duration_ns=None,service_duration_ns=None,captured_multiplier=None)
        result=direct_summary(c,p,s,**options)
        self.assertTrue(result['quality_verified']);self.assertEqual(result['measurement']['counts']['error'],1)
        self.assertIsNone(result['measurement']['full_call_success']['p99_ns'])
        with self.assertRaises(ValueError):direct_summary(c,[p[0],p[-1]|dict(terminal_count=0)],s,**options)

    def test_existing_project_is_never_cleaned_and_partial_start_raw_is_retained(self):
        from scripts import compose_functional as cf
        plan=(cf.ROOT/'load/functional-plan.json').read_bytes()
        for collision in (True,False):
            with self.subTest(collision=collision),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'load').mkdir();(root/'load/functional-plan.json').write_bytes(plan)
                def readonly(args,*a,**kw):
                    output=b'{"NCPU":12}' if args[:2]==['docker','info'] else b'a'*40 if 'rev-parse' in args else b''
                    return subprocess.CompletedProcess(args,0,output,b'')
                def process(args,**kw):
                    return subprocess.CompletedProcess(args,1 if 'up' in args else 0,
                        b'{"partial":"boot bytes"}\n' if 'logs' in args else b'partial start',b'original stderr')
                container={'Id':'owned','Config':{'Labels':{'com.docker.compose.service':'replica-1'}},'State':{'ExitCode':0}}
                with patch('scripts.calibration_direct.cf.ROOT',root),patch('scripts.calibration_direct.cf.command',side_effect=readonly),\
                     patch('scripts.calibration_direct.cf.image_environment',return_value=({},{})),\
                     patch('scripts.calibration_direct.cf.inspect_project',side_effect=[[container]] if collision else [[],[container],[container]]),\
                     patch('scripts.calibration_direct.cf.cleanup') as cleanup,patch('scripts.calibration_direct.subprocess.run',side_effect=process):
                    with self.assertRaises(ValueError):run(Namespace(**(inputs()|dict(artifact_budget_mib=512))))
                    directory=next((root/'experiment-data/calibration').iterdir())
                    report=json.loads((directory/'report.json').read_text())
                    self.assertEqual(report['status'],'failed');self.assertTrue((directory/'SHA256SUMS').exists())
                    self.assertEqual(json.loads((directory/'inputs.json').read_text())['artifact_budget_mib'],512)
                    self.assertEqual(json.loads((directory/'manifest.json').read_text())['max_payload_bytes'],512<<20)
                    if collision:
                        cleanup.assert_not_called()
                    else:
                        cleanup.assert_called_once()
                        self.assertEqual((directory/'replica.stdout').read_bytes(),b'{"partial":"boot bytes"}\n')

    def test_execution_error_is_not_lost_when_manifest_also_fails(self):
        from scripts import compose_functional as cf
        from scripts.artifact_retention import RetentionError
        plan=(cf.ROOT/'load/functional-plan.json').read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'load').mkdir();(root/'load/functional-plan.json').write_bytes(plan)
            def command(args,*a,**kw):
                return subprocess.CompletedProcess(args,0,b'{"NCPU":12}' if args[:2]==['docker','info'] else b'a'*40,b'')
            failure=RetentionError('manifest overflow')
            with patch('scripts.calibration_direct.cf.ROOT',root),patch('scripts.calibration_direct.cf.command',side_effect=command),\
                patch('scripts.calibration_direct.cf.image_environment',return_value=({},{})),\
                patch('scripts.calibration_direct.cf.inspect_project',return_value=[dict(Id='foreign')]),\
                patch('scripts.calibration_direct.cf.cleanup') as cleanup,\
                patch('scripts.calibration_direct.write_manifest',side_effect=failure):
                with self.assertRaises(BaseExceptionGroup) as caught:run(Namespace(**inputs()))
            self.assertEqual(len(caught.exception.exceptions),2)
            self.assertIsInstance(caught.exception.exceptions[0],ValueError)
            self.assertIs(caught.exception.exceptions[1],failure);cleanup.assert_not_called()
            directory=next((root/'experiment-data/calibration').iterdir())
            report=json.loads((directory/'report.json').read_text())
            self.assertEqual(report['status'],'failed');self.assertFalse(report['quality_verified'])
            self.assertIn(str(caught.exception.exceptions[0]),report['failure_reason'])
            self.assertIn('manifest overflow',report['retention_error'])


if __name__=='__main__':unittest.main()
