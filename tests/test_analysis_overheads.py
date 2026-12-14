"""Known E10 fixtures; no performance measurements are executed."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests import test_e10_benchmarks as fixtures
from scripts import e10_benchmarks as e10
from analysis.overhead_inputs import read_overhead,overhead_inventory
from analysis.artifacts import publish_overheads,verify_analysis
from analysis.figure_data import extract_tables
from analysis.figures import render_figures,verify_figures


def fixture(stack, *, failed=False, host='fixture-host', pilot=False):
    parent=Path(stack.enter_context(tempfile.TemporaryDirectory()));raw=parent/'raw'
    with ExitStack() as temporary:
        repo,created,plan,state,source,invoke=fixtures.E10CollectionTests().setup_fixture(temporary)
        source.return_value=source.return_value|dict(untracked_code=[],files=[dict(path='routing/e10_bench_test.go',bytes=100,sha256='c'*64)])
        state['failure']=failed
        if pilot:plan=e10.build_plan(mode='pilot',repeats=1,benchtime='1s',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        if failed:
            with unittest.TestCase().assertRaises(ValueError):e10.collect(plan,created,repo=repo,invoke=invoke)
        else:e10.collect(plan,created,repo=repo,invoke=invoke,operator_ready=pilot)
        shutil.copytree(created,raw)
    meta=json.loads((raw/'environment.json').read_text('utf-8'));meta['host']=dict(system='fixtureOS',release='fixtureRelease',machine='fixtureCPU',node=host)
    (raw/'environment.json').write_text(json.dumps(meta),encoding='utf-8');resign(raw)
    return parent,raw


def resign(raw):
    (raw/'manifest.json').unlink();(raw/'SHA256SUMS').unlink();e10._seal(raw)


class OverheadAnalysisTests(unittest.TestCase):
    def test_exact_metrics_namespaced_processes_and_false_scientific_flags(self):
        with ExitStack() as stack:
            _,raw=fixture(stack);value=read_overhead(raw)
            self.assertEqual(len(value['observations']),18);self.assertEqual(value['mode'],'functional_smoke')
            self.assertFalse(value['performance_sample']);self.assertFalse(value['qualified_overhead'])
            self.assertEqual(len({r['process_id'] for r in value['observations']}),18)
            self.assertEqual(value['observations'][0]['metrics']['ns/op'],100)
            self.assertTrue(all(r['block_id'].startswith(value['collection_id']+':') for r in value['observations']))
            names=[e['path'] for e in overhead_inventory(raw)['files']]
            self.assertEqual(names,sorted(names),'inventory identity must use OS-independent filename ordering')

    def test_failed_attempt_keeps_all_planned_slots_with_null_metrics(self):
        with ExitStack() as stack:
            _,raw=fixture(stack,failed=True);value=read_overhead(raw)
            self.assertEqual(len(value['observations']),18)
            self.assertTrue(all(not r['available'] and r['metrics'] is None for r in value['observations']))
            self.assertEqual(sum(r['reason']=='not_started' for r in value['observations']),17)

    def test_grouping_separates_host_and_mode_and_unknown_is_unique(self):
        with ExitStack() as stack:
            _,a=fixture(stack);_,b=fixture(stack);_,c=fixture(stack,host='another-host');_,d=fixture(stack,pilot=True)
            values=[read_overhead(p) for p in (a,b,c,d)]
            self.assertEqual(values[0]['series_key'],values[1]['series_key'])
            self.assertNotEqual(values[0]['collection_id'],values[1]['collection_id'])
            self.assertNotEqual(values[0]['series_key'],values[2]['series_key'])
            self.assertNotEqual(values[0]['series_key'],values[3]['series_key'])
            for p in (a,b):
                meta=json.loads((p/'environment.json').read_text('utf-8'));meta['source']['files']=[]
                (p/'environment.json').write_text(json.dumps(meta));resign(p)
            x,y=read_overhead(a),read_overhead(b)
            self.assertEqual(x['group_context'],'unknown_unique_collection');self.assertNotEqual(x['series_key'],y['series_key'])

    def test_bounds_tamper_and_duplicate_copies_rejected(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack)
            with self.assertRaises(ValueError):read_overhead(raw,max_bytes=100)
            for value in (True,0,(32<<20)+1):
                with self.assertRaises(ValueError):overhead_inventory(raw,max_bytes=value)
            clone=repo/'copy';shutil.copytree(raw,clone)
            with self.assertRaises(ValueError):publish_overheads([dict(root=raw),dict(root=clone)],repo/'duplicate')
            with self.assertRaises(ValueError):publish_overheads([dict(root=raw),dict(root=raw)],repo/'same')
            with (raw/'e10_0001.stdout').open('ab') as f:f.write(b'tampered')
            with self.assertRaises(ValueError):read_overhead(raw)

    def test_normal_publication_table_coverage_and_no_overwrite(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack);out=repo/'analysis';result=publish_overheads([dict(root=raw)],out)
            self.assertEqual(verify_analysis(out)['status'],'storage_only');self.assertFalse(result['h5_eligible'])
            tables=extract_tables(result);rows=tables['tables']['V08']
            self.assertEqual(len([r for r in rows if r['section']=='microbenchmark']),18)
            self.assertEqual({r['null_reason'] for r in rows if r['section']!='microbenchmark'},
                {'fast_http_not_collected','lean_reference_not_collected'})
            self.assertTrue(all(r['elapsed_ns_per_op']==100 for r in rows if r['plottable']))
            self.assertFalse(tables['coverage']['V08']['performance_data_available'])
            self.assertEqual(tables['coverage']['V08']['incomplete_sections'],['fast_http','lean_reference'])
            with self.assertRaises(ValueError):publish_overheads([dict(root=raw)],out)
            with self.assertRaises(ValueError):publish_overheads([dict(root=raw)],raw/'nested')

    def test_raw_and_analyzer_late_changes_rejected_before_publication(self):
        from analysis import artifacts
        with ExitStack() as stack:
            repo,raw=fixture(stack);original=artifacts._write_json;done=False
            def write(path,value,budget):
                nonlocal done
                result=original(path,value,budget)
                if not done:
                    done=True;(raw/'extra.txt').write_text('late mutation')
                return result
            with patch.object(artifacts,'_write_json',side_effect=write),self.assertRaises(ValueError):publish_overheads([dict(root=raw)],repo/'late')
            self.assertFalse((repo/'late').exists())

        with ExitStack() as stack:
            repo,raw=fixture(stack)
            with patch.object(artifacts,'_sources',side_effect=[{},dict(changed=True)]),self.assertRaisesRegex(ValueError,'analyzer sources changed'):
                publish_overheads([dict(root=raw)],repo/'changed-analyzer')
            self.assertFalse((repo/'changed-analyzer').exists())

    def test_cli_accepts_only_raw_descriptor_and_publishes_no_science_claim(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack);descriptor=repo/'inputs.json'
            descriptor.write_text(json.dumps(dict(overheads=[dict(root='raw')])),encoding='utf-8')
            command=[sys.executable,'-m','analysis','overheads','--inputs',str(descriptor),'--output',str(repo/'out')]
            result=subprocess.run(command,cwd=Path(__file__).resolve().parents[1],capture_output=True,timeout=60)
            self.assertEqual(result.returncode,0,result.stderr);self.assertFalse(json.loads(result.stdout)['research_results'])
            descriptor.write_text(json.dumps(dict(overheads=[dict(root='raw',cached_report=True)])),encoding='utf-8')
            failed=subprocess.run(command[:-1]+[str(repo/'bad')],cwd=Path(__file__).resolve().parents[1],capture_output=True,timeout=60)
            self.assertNotEqual(failed.returncode,0);self.assertFalse((repo/'bad').exists())

    def test_table_unknown_cpu_is_null_and_false_metrics_or_science_rejected(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack);result=publish_overheads([dict(root=raw)],repo/'out')
            missing=deepcopy(result);missing['overheads'][0]['observations'][0]['metrics'].pop('cpu-ns/op')
            row=next(r for r in extract_tables(missing)['tables']['V08'] if r['section']=='microbenchmark')
            self.assertIsNone(row['process_cpu_ns_per_op'])
            for change in ('boolean','h5','duplicate'):
                bad=deepcopy(result)
                if change=='boolean':bad['overheads'][0]['observations'][0]['metrics']['ns/op']=True
                elif change=='h5':bad['h5_eligible']=True
                else:bad['overheads'][0]['observations'][1]=deepcopy(bad['overheads'][0]['observations'][0])
                with self.subTest(change=change),self.assertRaises(ValueError):extract_tables(bad)

    def test_descriptor_and_output_bounds_rejected(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack)
            for kwargs in ({'max_total_bytes':True},{'max_bytes_per_collection':0},{'max_output_bytes':100}):
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):publish_overheads([dict(root=raw)],repo/'bad',**kwargs)
            with self.assertRaises(ValueError):publish_overheads([dict(root=raw)]*17,repo/'too_many')
            self.assertFalse((repo/'bad').exists())

    def test_renderer_mandatory_smoke_label_and_real_units(self):
        with ExitStack() as stack:
            repo,raw=fixture(stack);out=repo/'analysis';publish_overheads([dict(root=raw)],out)
            catalog=render_figures(out,repo/'figures',data_label='SYNTHETIC TEST FIXTURE')
            entry=next(r for r in catalog['entries'] if r['id']=='V08');self.assertEqual(entry['status'],'rendered')
            self.assertEqual(entry['coverage']['incomplete_sections'],['fast_http','lean_reference'])
            self.assertEqual(verify_figures(repo/'figures')['status'],'storage_only')
            svg=''.join((repo/'figures'/p).read_text('utf-8') for p in entry['files'] if p.endswith('.svg'))
            self.assertIn('NOT PERFORMANCE ESTIMATE',svg);self.assertIn('process CPU',svg)


if __name__=='__main__':unittest.main()
