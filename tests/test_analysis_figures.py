"""Known calculation DTOs and labelled synthetic charts, never research results."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from analysis.artifacts import DEFAULTS,FILES,verify_analysis,_sources
from analysis.batches import _summarize
from analysis.figure_data import extract_tables,PENDING
from analysis.figures import render_figures,verify_figures
from scripts.artifact_retention import index_bytes,sync_directory,publish_directory
from tests.test_analysis_batches import paired_blocks
from tests.test_analysis_contrasts import cohort,configurations

ROOT=Path(__file__).resolve().parents[1]


def report_fixture():
    comparisons={}
    for h in ('H1','H2','H3'):
        spec,blocks=paired_blocks(h);comparisons[h]=_summarize(h,spec,blocks,resamples=40,seed=91001)
    calculations={};runs={}
    for i,config in enumerate(configurations('H1')):
        run='synthetic:'+str(i);m=cohort(run,n=10,late=i,width=300000000000)
        resolution=dict(config=config,load_plan=dict(start_rate_rps=500))
        transition=dict(event_id='synthetic_boundary',timing_basis='synthetic_fixed_client_clock',variants=dict(nominal=dict(
            status='observed' if i==0 else 'right_censored',adaptation_time_ns=0 if i==0 else None,
            horizon_ns=90000000000,right_censored=i==1,null_reason=None if i==0 else 'right_censored',reference=dict(stable=True))))
        verification=dict(gates={k:dict(status='pass',reasons=[]) for k in ('integrity','execution','configuration','events','generator','physical','timeline')},
            observations=dict(arrival_counts=dict(planned=10,actual=10,dropped=0,gap=0)),receipt_status='completed')
        calculations[run]=dict(status='descriptive_calculated',resolution=resolution,measurement=m,
            input_inventory_sha256=str(i)*64,transitions=dict(status='calculated',events=[transition]))
        runs[run]=dict(retained=True,verification=verification)
    attempts=[dict(attempt=a,block_index=0,state='observed' if a==1 else 'not_needed',jobs=[dict(job_index=i,run_id='synthetic:'+str(i) if a==1 else None,
        state='finished' if a==1 else 'not_attempted',verdict=dict(kind='observed',reason='') if a==1 else None) for i in range(2)]) for a in (1,2)]
    batch=dict(batch_id='synthetic_plot_fixture',blocks=[dict(descriptive_attempt_selected=True,member_run_ids=list(calculations))],
        run_calculations=calculations,audit=dict(attempts=attempts,runs=runs,gates=dict(schedule=dict(status='pass',reasons=[]))))
    return dict(schema_version=1,protocol_version=2,kind='observed_primary_batch_calculation',scope='descriptive_functional',
        fixture_kind='synthetic_calculation_dto_not_a_run',research_results=False,h1_eligible=False,h2_eligible=False,h3_eligible=False,
        precision_evidence_verified=False,scientific_conclusion=None,scientific_blockers=['precision','frozen_protocol'],
        comparisons=comparisons,batches=[batch])


def write_artifact(path,report):
    path.mkdir();inputs=dict(schema_version=1,protocol_version=2,kind='descriptive_analysis_inputs',research_results=False,
        batches=[dict(root='synthetic_dto_not_executed')],analysis_options=DEFAULTS)
    for name,value in zip(FILES,(report,inputs)): (path/name).write_bytes(index_bytes(value))
    resign(path)


def resign(path):
    (path/'checksums.sha256').write_bytes(''.join(hashlib.sha256((path/name).read_bytes()).hexdigest()+'  '+name+'\n' for name in FILES).encode('ascii'))


class FigureTests(unittest.TestCase):
    def test_known_effects_scales_zero_censor_counts_and_no_borrowed_mutations(self):
        report=report_fixture();before=deepcopy(report);data=extract_tables(report)
        aggregate=next(r for r in data['tables']['V02'] if r['hypothesis']=='H1' and r['endpoint']=='violation_difference' and
            r['variant']=='nominal' and r['kind']=='aggregate')
        self.assertAlmostEqual(aggregate['value'],-.1);self.assertAlmostEqual(aggregate['ci_lower'],-.1)
        self.assertEqual(aggregate['scale'],'fraction_difference')
        native=next(r for r in data['tables']['V02'] if r['hypothesis']=='H2' and r['endpoint']=='log_native_ratio' and r['kind']=='aggregate')
        self.assertEqual(native['value'],1);self.assertEqual(native['interval_name'],'native_http_duration_ns')
        self.assertEqual({r['status'] for r in data['tables']['V07']},{'observed','right_censored'})
        self.assertIn(0,[r['adaptation_s'] for r in data['tables']['V07']])
        self.assertEqual(data['validity_counts']['nominal_slots'],2);self.assertEqual(data['validity_counts']['assigned_runs'],2)
        self.assertEqual(len(data['tables']['V11']),4)
        data['tables']['V11'][0]['verdict']['reason']='changed output';self.assertEqual(report,before)

    def test_missing_nominal_coverage_has_no_subset_ci_and_unselected_points_are_retained(self):
        report=report_fixture();spec,blocks=paired_blocks('H1');blocks={k:v for k,v in blocks.items() if k[1]==2001}
        report['comparisons']['H1']=_summarize('H1',spec,blocks,resamples=20,seed=1)
        report['batches'][0]['blocks'][0]['descriptive_attempt_selected']=False
        data=extract_tables(report)
        self.assertTrue(all(r['value'] is None and r['ci_lower'] is None for r in data['tables']['V02'] if r['hypothesis']=='H1' and r['kind']=='aggregate'))
        self.assertTrue(data['tables']['V10']);self.assertTrue(all(not r['selected'] for r in data['tables']['V10']))
        self.assertTrue(all(r['scientific_conclusion'] is None for r in data['tables']['V12']))
        bad=report_fixture();next(iter(bad['batches'][0]['run_calculations'].values()))['measurement']['cohort_goodput_rps']=float('nan')
        with self.assertRaises(ValueError): extract_tables(bad)
        bad=report_fixture();next(iter(bad['batches'][0]['run_calculations'].values()))['measurement']['error_fraction']=1.1
        with self.assertRaises(ValueError): extract_tables(bad)
        bad=report_fixture();v=next(iter(bad['batches'][0]['audit']['runs'].values()))['verification']
        v['gates']['generator']=dict(status='fail',reasons=['known synthetic long diagnostic '+'x'*5000])
        self.assertIn('x'*5000,extract_tables(bad)['tables']['V11'][0]['failures'])

    def test_exact_repeat_export_labels_catalog_and_storage_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,report_fixture())
            first=render_figures(source,parent/'one',data_label='SYNTHETIC TEST DATA');second=render_figures(source,parent/'two',data_label='SYNTHETIC TEST DATA')
            self.assertEqual(first,second);self.assertEqual({e['id'] for e in first['entries'] if e['status']=='rendered'},{'V02','V07','V10','V11','V12'})
            self.assertEqual({e['id'] for e in first['entries'] if e['status']=='not_implemented'},set(PENDING))
            for path in (parent/'one').iterdir(): self.assertEqual(path.read_bytes(),(parent/'two'/path.name).read_bytes(),path.name)
            self.assertEqual(verify_figures(parent/'one')['status'],'storage_only')
            svg=(parent/'one/V02-H1.svg').read_text('utf-8');ET.fromstring(svg)
            self.assertIn('SYNTHETIC TEST DATA',svg);self.assertIn('scientific prerequisites unverified',svg)
            self.assertIn('normalized_config_sha256',svg);self.assertNotIn('<dc:date>',svg)
            self.assertEqual((parent/'one/V02-H1.png').read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
            from PIL import Image
            with Image.open(parent/'one/V02-H1.png') as png: self.assertIn('normalized_config_sha256',png.info['Description'])
            (parent/'one/extra').write_text('x')
            with self.assertRaises(ValueError): verify_figures(parent/'one')
            (parent/'one/extra').unlink();catalog=deepcopy(first);catalog['research_results']=True
            (parent/'one/figures.json').write_bytes(index_bytes(catalog))
            payloads=sorted(p for p in (parent/'one').iterdir() if p.name!='checksums.sha256')
            (parent/'one/checksums.sha256').write_bytes(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in payloads).encode('ascii'))
            with self.assertRaisesRegex(ValueError,'invalid figure catalog'): verify_figures(parent/'one')

    def test_preflight_missing_inputs_collision_and_budget_leave_no_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,report_fixture());existing=parent/'exists';existing.mkdir()
            with self.assertRaises(ValueError): render_figures(source,source/'nested')
            with self.assertRaises(ValueError): render_figures(source,existing)
            with self.assertRaises(ValueError): render_figures(source,parent/'small',max_output_bytes=1)
            self.assertFalse((parent/'small').exists());self.assertFalse(list(parent.glob('.arr-figures-*')))
            (source/'analysis.json').write_bytes(b'changed')
            with self.assertRaises(ValueError): render_figures(source,parent/'bad')
            self.assertFalse((parent/'bad').exists())

    def test_late_same_size_inputs_mutation_and_atomic_collision_preserve_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,report_fixture());before=verify_analysis(source)
            def mutate(path):
                sync_directory(path)
                if Path(path).name=='figures':
                    raw=(source/'inputs.json').read_bytes();changed=raw.replace(b'synthetic_dto',b'xynthetic_dto')
                    self.assertEqual(len(raw),len(changed));(source/'inputs.json').write_bytes(changed);resign(source)
            with patch('analysis.figures.sync_directory',side_effect=mutate),self.assertRaises(ValueError):
                render_figures(source,parent/'late',data_label='SYNTHETIC TEST DATA')
            self.assertEqual(verify_analysis(source)['analysis_sha256'],before['analysis_sha256'])
            self.assertNotEqual(verify_analysis(source)['inputs_sha256'],before['inputs_sha256']);self.assertFalse((parent/'late').exists())
            out=parent/'race'
            def collide(stage,destination):
                destination.mkdir();(destination/'foreign').write_text('keep');publish_directory(stage,destination)
            with patch('analysis.figures.publish_directory',side_effect=collide),self.assertRaises(ValueError): render_figures(source,out)
            self.assertEqual((out/'foreign').read_text(),'keep')

    def test_only_unavailable_data_produces_tables_not_placeholder_curves_and_cli_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';report=report_fixture()
            report['comparisons']={};report['batches'][0]['blocks'][0]['descriptive_attempt_selected']=False
            for c in report['batches'][0]['run_calculations'].values():
                for e in c['transitions']['events']:
                    e['variants']['nominal'].update(status='unavailable',adaptation_time_ns=None,horizon_ns=None,right_censored=False,null_reason='unstable_reference')
            write_artifact(source,report)
            command=[sys.executable,'-m','analysis','figures','--input',str(source),'--output',str(parent/'figures'),'--data-label','SYNTHETIC TEST DATA']
            result=subprocess.run(command,cwd=ROOT,env=os.environ|dict(PYTHONUTF8='1'),capture_output=True,text=True,encoding='utf-8',timeout=90)
            self.assertEqual(result.returncode,0,result.stderr)
            catalog=json.loads((parent/'figures/figures.json').read_bytes())
            states={e['id']:e['status'] for e in catalog['entries']}
            self.assertEqual(states['V07'],'table_only');self.assertEqual(states['V10'],'table_only');self.assertEqual(states['V02'],'unavailable')
            self.assertFalse(list((parent/'figures').glob('V07*.svg')))
            result=subprocess.run([sys.executable,'-m','analysis','verify-figures','--input',str(parent/'figures')],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=30)
            self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['status'],'storage_only')

    def test_late_renderer_source_fingerprint_change_prevents_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,report_fixture())
            original=_sources();changed=deepcopy(original);changed['files'][0]['sha256']='0'*64
            with patch('analysis.figures._sources',side_effect=[original,changed]),self.assertRaisesRegex(ValueError,'renderer sources changed'):
                render_figures(source,parent/'out',data_label='SYNTHETIC TEST DATA')
            self.assertFalse((parent/'out').exists());self.assertFalse(list(parent.glob('.arr-figures-*')))


if __name__=='__main__': unittest.main()
