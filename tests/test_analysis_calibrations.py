"""Synthetic capacity reader vectors; these are not benchmark results."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from analysis.calibration_inputs import read_calibration,calibration_inventory
from analysis.artifacts import publish_calibrations,verify_analysis
from analysis.figure_data import extract_tables
from scripts import calibration_direct as cd,calibration_equal as ce
from scripts.artifact_retention import index_bytes,sync_directory
from scripts.monotonic_direct import CLOCK_SOURCE
from tests.test_monotonic_direct import data,stream

ROOT=Path(__file__).resolve().parents[1]


def resign(root,*,max_bytes=256<<20):
    for name in ('manifest.json','SHA256SUMS'):
        (root/name).unlink(missing_ok=True)
    cd.write_manifest(root,max_bytes=max_bytes)


def fixture(root,*,equal=False,dropped=0,warmup=0,connection_rate=None):
    root.mkdir();clients,physical,summary,anchor,options=data();run_id=clients[0]['run_id']
    replicas=ce.REPLICAS if equal else ('replica-1',);rows=[];streams={r:[physical[0]|dict(replica_id=r)] for r in replicas}
    for i in range(warmup+10-dropped):
        r=replicas[i%len(replicas)];key=f'{run_id}:{i}';offset=i*10**9
        rows.append(clients[0]|dict(request_id=key,work_index=i,replica_id=r,send_offset_ns=offset,
            terminal_offset_ns=offset+11000000))
        streams[r].append(physical[1]|dict(replica_id=r,request_id=key,terminal_sequence=len(streams[r]),
            admit_offset_ns=offset+1,start_offset_ns=offset+2,end_offset_ns=offset+3))
    for r in replicas:streams[r].append(physical[-1]|dict(replica_id=r,terminal_count=len(streams[r])-1,offset_ns=(warmup+11)*10**9))
    summary.update(planned=warmup+10,actual=len(rows),terminal=len(rows),iterations=len(rows),dropped_iterations=dropped,
        achieved_rate_rps=len(rows)/(warmup+10))
    inputs=dict(replica='replica-1',rate=1,seconds=10,warmup=warmup,vus=1,seed=1001,replica_cpus='0',generator_cpus='1',
        target_mode='replica',observe_generator=False,generator_cpu_quota=0,replica_cpu_quota=0,
        monotonic_k6_binary='/not-required-on-analysis-host/k6')
    if equal:inputs.update(equal_direct=True,generator_gomaxprocs=1)
    if connection_rate is not None:inputs['connection_rate']=connection_rate
    plan=json.loads((ROOT/'load/functional-plan.json').read_text('utf-8'))
    plan.update(run_id=run_id,endpoint='http://replica-1:8080/v1/work',workload_seed='1001',
        preallocated_vus=1,max_vus=1,**cd.build_load_schedule(1,10,warmup,connection_rate))
    fresh=ce.equal_summary(rows,streams,summary,run_id=run_id,warmup=warmup,seconds=10) if equal else cd.direct_summary(
        rows,streams['replica-1'],summary,run_id=run_id,replica='replica-1',warmup=warmup,seconds=10,clock_source=CLOCK_SOURCE)
    reference=dict(sha256='b'*64,clock_source=CLOCK_SOURCE)
    documents={'inputs.json':inputs,'report.json':dict(schema_version=1,protocol_version=2,kind='equal_direct_calibration_observation' if equal else 'direct_replica_calibration_observation',
        run_id=run_id,status='observed',clock_source=CLOCK_SOURCE,cleanup_verified=True,
        producer_reference=reference,**fresh),'load-plan.json':plan,'generator-summary.json':summary,
        'producer-monotonic-origin.json':anchor,'producer-reference.json':reference,'owner.json':dict(run_id=run_id),
        'environment.json':dict(ID='synthetic-host',NCPU=2),'settings-before.json':[
            dict(image_id='sha256:'+'a'*64,labels={'com.docker.compose.service':'replica-1'})]}
    if equal:
        documents['equal-targets.json']=ce.targets();ce.capture_sources(root)
    for name,value in documents.items():(root/name).write_bytes(index_bytes(value))
    (root/'client-events.jsonl').write_bytes(b''.join(index_bytes(r) for r in rows))
    (root/'k6.stdout').write_bytes(stream(rows,summary,anchor))
    for r,records in streams.items():(root/(r+'.stdout' if equal else 'replica.stdout')).write_bytes(b''.join(index_bytes(v) for v in records))
    resign(root);return documents


class CalibrationInputsTests(unittest.TestCase):
    def test_explicit_512_budget_replays_and_budget_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';docs=fixture(root,equal=True)
            docs['inputs.json']['artifact_budget_mib']=512
            (root/'inputs.json').write_bytes(index_bytes(docs['inputs.json']))
            resign(root,max_bytes=512<<20)
            self.assertEqual(read_calibration(root)['status'],'calculated')
            resign(root)
            with self.assertRaisesRegex(ValueError,'input/manifest byte budget mismatch'):read_calibration(root)

    def test_staged_110_second_origin_replays_without_qualifying_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root,equal=True,warmup=110,connection_rate=1)
            value=read_calibration(root)
            self.assertEqual(value['warmup_seconds'],110)
            self.assertEqual(value['measurement']['counts']['sent'],10)
            self.assertEqual(value['measurement']['counts']['success'],10)
            self.assertFalse(value['qualified_capacity']);self.assertFalse(value['research_results'])
            self.assertEqual(value['status'],'calculated')

    def test_publish_figures_cli_and_storage_only_verification(self):
        from analysis.figures import render_figures,verify_figures
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,equal=True);before=calibration_inventory(raw)
            descriptor=parent/'inputs.json';descriptor.write_bytes(index_bytes(dict(calibrations=[dict(root='raw')])))
            command=[sys.executable,'-m','analysis','calibrations','--inputs',str(descriptor),'--output',str(parent/'out')]
            result=subprocess.run(command,cwd=ROOT,env=os.environ|dict(PYTHONUTF8='1'),capture_output=True,
                text=True,encoding='utf-8',timeout=60)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['status'],'descriptive_calibrations_published')
            self.assertEqual(verify_analysis(parent/'out')['status'],'storage_only')
            report=json.loads((parent/'out/analysis.json').read_text('utf-8'))
            row=extract_tables(report)['tables']['V01'][0]
            self.assertTrue(row['plottable']);self.assertEqual(row['goodput_rps'],1)
            self.assertEqual(row['full_call_p99_ms'],11);self.assertEqual(row['error_fraction'],0)
            self.assertEqual(row['global_planned'],10)
            from analysis.figures import _capacity_figures
            from matplotlib.figure import Figure
            captured=[]
            _capacity_figures(dict(tables={'V01':[row|dict(offered_rps=100)]},contexts=[]),
                lambda width,height:Figure(figsize=(width,height)),lambda fig,*args:captured.append(fig))
            self.assertGreater(captured[0].axes[0].get_ylim()[1],100,'offered reference must remain inside axes')
            catalog=render_figures(parent/'out',parent/'figures',data_label='SYNTHETIC TEST DATA')
            self.assertEqual(next(e for e in catalog['entries'] if e['id']=='V01')['status'],'rendered')
            absent=next(e for e in catalog['entries'] if e['id']=='V08')
            self.assertEqual(absent['status'],'unavailable');self.assertEqual(absent['null_reason'],'no_source_rows');self.assertEqual(absent['files'],[])
            self.assertFalse(verify_figures(parent/'figures')['research_results'])
            render_figures(parent/'out',parent/'figures-repeat',data_label='SYNTHETIC TEST DATA')
            for path in (parent/'figures').iterdir():
                self.assertEqual(path.read_bytes(),(parent/'figures-repeat'/path.name).read_bytes(),path.name)
            self.assertEqual(calibration_inventory(raw),before)
            from tests.test_analysis_artifacts import resign as resign_analysis
            report['calibrations'][0]['qualified_capacity']=True
            (parent/'out/analysis.json').write_bytes(index_bytes(report));resign_analysis(parent/'out')
            with self.assertRaisesRegex(ValueError,'approval flags'):verify_analysis(parent/'out')

    def test_publisher_overlap_duplicates_budgets_and_late_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw)
            for inputs,out,options in (([dict(root=raw)],raw/'nested',{}),
                ([dict(root=raw),dict(root=raw)],parent/'out',{}),
                ([dict(root=raw)],parent/'out',dict(max_total_bytes=1)),
                ([dict(root=raw)],parent/'out',dict(max_output_bytes=1)),
                ([dict(root=raw,cached=True)],parent/'out',{})):
                with self.subTest(options=options),self.assertRaises(ValueError):publish_calibrations(inputs,out,**options)
            self.assertFalse((parent/'out').exists());self.assertFalse(list(parent.glob('.arr-analysis-*')))
            def mutate(path):
                sync_directory(path)
                if Path(path).name=='artifact':
                    with (raw/'report.json').open('ab') as stream:stream.write(b' ')
            with patch('analysis.artifacts.sync_directory',side_effect=mutate),self.assertRaises(ValueError):
                publish_calibrations([dict(root=raw)],parent/'out')
            self.assertFalse((parent/'out').exists());self.assertFalse(list(parent.glob('.arr-analysis-*')))

    def test_primary_router_requires_constant_healthy_attested_endpoint(self):
        from tests.test_analysis_figures import report_fixture
        report=report_fixture()
        for calculation in report['batches'][0]['run_calculations'].values():
            cfg=calculation['resolution']['config'];cfg['events']=[];cfg['initial_states']=[]
            cfg['workload']['distribution']='deterministic';cfg['arrivals']['stages']=[dict(rate_rps=100,duration_s=300,transition='hold')]
            calculation['resolution']['load_plan']['endpoint']='http://router:8080/v1/work'
        rows=extract_tables(report)['tables']['V01'];self.assertTrue(all(r['plottable'] for r in rows))
        self.assertEqual({r['path_kind'] for r in rows},{'router'})
        next(iter(report['batches'][0]['run_calculations'].values()))['resolution']['load_plan']['endpoint']='http://replica-1:8080/v1/work'
        self.assertEqual(sum(r['plottable'] for r in extract_tables(report)['tables']['V01']),1)

    def test_all_error_and_empty_cohorts_keep_latency_null_not_zero(self):
        from analysis.figure_data import _capacity_metrics
        from analysis.cohorts import summarize_cohort
        clients,*_=data();run_id=clients[0]['run_id']
        error=clients[0]|dict(outcome='queue_full',status=503,error_code='queue_full')
        for events in ([],[error]):
            m=summarize_cohort(events,expected_run_id=run_id,start_ns=0,end_ns=10**9,sent_count=len(events))
            row=_capacity_metrics(m);self.assertIsNone(row['full_call_p99_ms']);self.assertTrue(row['p99_null_reason'])
            self.assertEqual(row['goodput_rps'],0)
            self.assertEqual(row['error_fraction'],1 if events else None)

    def test_single_equal_raw_recalculation_and_offline_no_sdk_dependency(self):
        for equal in (False,True):
            with self.subTest(equal=equal),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';fixture(root,equal=equal);before=calibration_inventory(root)
                result=read_calibration(root)
                self.assertEqual(result['status'],'calculated');self.assertEqual(result['N'],4 if equal else 1)
                self.assertEqual(result['measurement']['counts']['sent'],10)
                self.assertEqual(result['measurement']['full_call_success']['p99_ns'],11000000)
                self.assertFalse(result['research_results']);self.assertFalse(result['source_verified'])
                self.assertEqual(calibration_inventory(root),before)

    def test_closed_failed_legacy_and_generator_invalid_keep_unavailable_rows(self):
        for mode in ('failed','legacy','drops'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';docs=fixture(root,dropped=1 if mode=='drops' else 0)
                if mode!='drops':
                    report=docs['report.json'];report.update(status='failed' if mode=='failed' else 'observed')
                    if mode=='legacy':report.pop('clock_source')
                    (root/'report.json').write_bytes(index_bytes(report));resign(root)
                result=read_calibration(root)
                self.assertIsNone(result['measurement']);self.assertNotEqual(result['status'],'calculated')
                self.assertTrue(result['null_reason']);self.assertFalse(result['research_results'])

    def test_tampering_even_rehashed_cached_metrics_plan_or_identity_is_rejected(self):
        for name in ('hash','metric','plan','producer','physical','owner'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';docs=fixture(root)
                if name=='hash':(root/'client-events.jsonl').write_bytes(b'corrupt\n')
                else:
                    target={'metric':'report.json','plan':'load-plan.json','producer':'generator-summary.json','owner':'owner.json'}.get(name)
                    if name=='physical':(root/'replica.stdout').write_bytes(b'')
                    else:
                        value=deepcopy(docs[target])
                        if name=='metric':value['measurement']['full_call_success']['p99_ns']+=1
                        elif name=='plan':value['stages'][0]['target_rate_rps']=2
                        elif name=='producer':value['planned']=11
                        else:value['run_id']='foreign'
                        (root/target).write_bytes(index_bytes(value))
                    resign(root)
                with self.assertRaises(ValueError):read_calibration(root)

    def test_series_identity_separates_timing_resources_and_hosts_not_rate_seed(self):
        from analysis.calibration_inputs import _identity
        from scripts.verify_run import RunReader
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';docs=fixture(root);original=read_calibration(root)['series_key']
            reader=RunReader(root,{e['path']:e['sha256'] for e in calibration_inventory(root)['files']},100)
            changed=docs['inputs.json']|dict(rate=2,seed=2001)
            self.assertEqual(_identity(reader,changed,docs['report.json']['run_id'],CLOCK_SOURCE,'direct_single')[0],original)
            self.assertNotEqual(_identity(reader,changed|dict(warmup=30),docs['report.json']['run_id'],CLOCK_SOURCE,'direct_single')[0],original)
            # Requested profiles are kept in the identity even without enforcement proof.
            docs['inputs.json']['replica_cpus']='0-1';(root/'inputs.json').write_bytes(index_bytes(docs['inputs.json']));resign(root)
            self.assertNotEqual(read_calibration(root)['series_key'],original)
            with self.assertRaises(ValueError):read_calibration(root,max_bytes=1)
            with self.assertRaises(ValueError):read_calibration(root,max_records=1)
