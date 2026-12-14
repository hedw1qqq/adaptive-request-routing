"""Synthetic accounting stdout and metadata, never performance observations."""
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from tests import test_e10_benchmarks as fixtures
from scripts import e10_benchmarks as e10
from scripts.build_provenance import ProvenanceError
from analysis.overhead_inputs import read_overhead
from analysis.artifacts import publish_overheads,verify_analysis
from analysis.figure_data import extract_tables
from analysis.figures import render_figures,verify_figures

OPTIONS=dict(mode='functional_smoke',repeats=1,benchtime='1x',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])


def output(control='full',*,gomaxprocs=4):
    suffix=f'-{gomaxprocs}' if gomaxprocs!=1 else ''
    return fixtures.output(row=f'{control}/N4/C64{suffix}').replace(b'BenchmarkE10Cycle/',b'BenchmarkE10Accounting/')


def setup(stack,*,failed=False,family='accounting'):
    repo,destination,_,state,source,previous=fixtures.E10CollectionTests().setup_fixture(stack)
    source.return_value=source.return_value|dict(untracked_code=[],files=[dict(path='routing/e10_bench_test.go',bytes=100,sha256='c'*64)])
    state['failure']=failed
    def invoke(argv,**options):
        if argv[1]!='test':return previous(argv,**options)
        selection=next(v[len('-bench='):] for v in argv if v.startswith('-bench='))
        found=re.fullmatch(r'\^BenchmarkE10Accounting\$/\^(full|lean)\$/\^N(4|32|128)\$/\^C(1|64)\$',selection)
        if found is None:return previous(argv,**options)
        control,n,c=found.groups();state['benchmarks']+=1
        raw=fixtures.output(row=f'{control}/N{n}/C{c}-4').replace(b'BenchmarkE10Cycle/',b'BenchmarkE10Accounting/')
        prefix=options['evidence_prefix']
        Path(str(prefix)+'.stdout').write_bytes(raw);Path(str(prefix)+'.stderr').write_bytes(b'')
        if state['failure']:
            error=ProvenanceError('fixture exit');error.returncode=7;raise error
        return raw,b''
    return repo,destination,e10.build_plan(**OPTIONS,family=family),state,source,invoke


def resign(root):
    (root/'manifest.json').unlink();(root/'SHA256SUMS').unlink();e10._seal(root)


def fixture(stack,*,failed=False,family='accounting'):
    parent=Path(stack.enter_context(tempfile.TemporaryDirectory()));root=parent/'raw'
    with ExitStack() as temporary:
        repo,destination,plan,state,source,invoke=setup(temporary,failed=failed,family=family)
        if failed:
            with unittest.TestCase().assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
        else:e10.collect(plan,destination,repo=repo,invoke=invoke)
        shutil.copytree(destination,root)
    env=json.loads((root/'environment.json').read_text('utf-8'))
    env['host']=dict(system='fixtureOS',release='fixtureRelease',machine='fixtureCPU',node='fixture-host')
    (root/'environment.json').write_text(json.dumps(env),encoding='utf-8');resign(root)
    return parent,root


class AccountingPlanParserTests(unittest.TestCase):
    def test_registered_policy_plan_bytes_remain_unchanged(self):
        plan=e10.build_plan(**(OPTIONS|dict(mode='measurement',repeats=10,benchtime='1s')))
        self.assertEqual(hashlib.sha256(e10.index_bytes(plan)).hexdigest(),'54f823270380917878665c2f0563aa8c1ff5b4defbe2fcd5f6e5fbe2722b03c4')
        self.assertEqual(plan,e10.build_plan(**(OPTIONS|dict(mode='measurement',repeats=10,benchtime='1s')),family='policy'))

    def test_complete_balanced_pairs_and_independent_processes(self):
        plan=e10.build_plan(**(OPTIONS|dict(mode='measurement',repeats=10,benchtime='1s')),family='accounting')
        self.assertEqual(plan['kind'],'e10_accounting_plan');self.assertEqual(len(plan['jobs']),120)
        self.assertEqual(len({j['sample_id'] for j in plan['jobs']}),120)
        starts={(n,c):[] for n in (4,32,128) for c in (1,64)}
        for i in range(0,120,2):
            a,b=plan['jobs'][i:i+2]
            self.assertEqual((a['block'],a['policy'],a['n'],a['concurrency']),(b['block'],'p2c_lif',b['n'],b['concurrency']))
            self.assertEqual({a['control'],b['control']},{'full','lean'})
            starts[a['n'],a['concurrency']].append(a['control'])
        self.assertTrue(all(row.count('full')==row.count('lean')==5 for row in starts.values()))
        self.assertEqual(plan,e10.build_plan(**(OPTIONS|dict(mode='measurement',repeats=10,benchtime='1s')),family='accounting'))
        self.assertNotEqual(plan['jobs'],e10.build_plan(**(OPTIONS|dict(mode='measurement',repeats=10,benchtime='1s',order_seed=91002)),family='accounting')['jobs'])

    def test_smoke_pilot_and_strict_family_plan(self):
        for repeats in (1,2,3):
            plan=e10.build_plan(**(OPTIONS|dict(mode='pilot',repeats=repeats,benchtime='1s')),family='accounting')
            self.assertEqual(len(plan['jobs']),12*repeats);e10._validate_plan(plan)
        plan=e10.build_plan(**OPTIONS,family='accounting');self.assertFalse(plan['measurement_requested'])
        for value in ('unknown',True,None):
            with self.subTest(family=value),self.assertRaises(ValueError):e10.build_plan(**OPTIONS,family=value)
        for change in ('kind','control','extra','block'):
            altered=deepcopy(plan)
            if change=='kind':altered['kind']='e10_microbenchmark_plan'
            elif change=='control':altered['jobs'][0]['control']='p2c_dae'
            elif change=='block':altered['jobs'][0]['block']=1.0
            else:altered['new_field']=True
            with self.subTest(change=change),self.assertRaises(ValueError):e10._validate_plan(altered)

    def test_exact_parser_and_cross_family_rejection(self):
        for control in ('full','lean'):
            for gomax in (1,4):
                row=e10.parse_accounting_sample(output(control,gomaxprocs=gomax),control=control,n=4,concurrency=64,gomaxprocs=gomax,goos='linux',goarch='amd64')
                self.assertEqual((row['policy'],row['control'],row['metrics']['cpu-ns/op']),('p2c_lif',control,80))
                with self.assertRaises(ValueError):e10.parse_sample(output(control,gomaxprocs=gomax),policy='p2c_lif',n=4,concurrency=64,gomaxprocs=gomax,goos='linux',goarch='amd64')
        for raw in (fixtures.output(),output('lean'),output()+output(),output().replace(b'100 ns/op',b'NaN ns/op'),
                    output().replace(b'C64-4',b'C64-8'),output().replace(b'PASS',b'FAIL')):
            with self.subTest(raw=raw[:40]),self.assertRaises(ValueError):
                e10.parse_accounting_sample(raw,control='full',n=4,concurrency=64,gomaxprocs=4,goos='linux',goarch='amd64')


class AccountingCollectionAnalysisTests(unittest.TestCase):
    def test_close_control_values_have_visible_headroom(self):
        from matplotlib.figure import Figure
        from analysis.figures import _overhead_figures
        fields=('elapsed_ns_per_op','process_cpu_ns_per_op','allocated_bytes_per_op','allocations_per_op','pick_wait_ns_per_op')
        rows=[dict(section='lean_reference',plottable=True,series_key='known-close-values',concurrency=1,
            control=control,N=4,mode_label='FUNCTIONAL SMOKE: NOT PERFORMANCE ESTIMATE',**{f:value for f in fields})
            for control,value in (('full',100),('lean',99))]
        inspected=[]
        def inspect(fig,*args):
            for axis in fig.axes[:5]:
                maximum=max(max(line.get_ydata()) for line in axis.lines)
                self.assertGreaterEqual(axis.get_ylim()[1],maximum*1.05,'upper markers are clipped when controls have a narrow range')
            inspected.append(True)
        _overhead_figures(dict(tables=dict(V08=rows),contexts=[dict(series_key='known-close-values')]),
            lambda w,h:Figure(figsize=(w,h)),inspect)
        self.assertEqual(inspected,[True])

    def test_collection_uses_exact_separate_commands_and_preserves_all_cells(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=setup(stack)
            report=e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual(report['kind'],'e10_accounting_execution');self.assertEqual(state['benchmarks'],12)
            self.assertFalse(report['performance_sample']);self.assertEqual(state['cpus'],{0,1,2,3,4})
            checked=e10.verify_collection(destination);self.assertEqual(checked['kind'],'e10_accounting_verification')
            self.assertEqual(len(checked['observations']),12);self.assertTrue(all(r['available'] for r in checked['observations']))
            for sample in report['samples']:
                self.assertIn('-count=1',sample['argv']);self.assertIn('-run=^$',sample['argv'])
                self.assertIn('BenchmarkE10Accounting',next(v for v in sample['argv'] if v.startswith('-bench=')))
            before=(destination/'SHA256SUMS').read_bytes()
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual(before,(destination/'SHA256SUMS').read_bytes())

    def test_failure_and_readiness_are_not_promoted(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=setup(stack,failed=True)
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual(state['benchmarks'],1);self.assertEqual(state['cpus'],{0,1,2,3,4})
            checked=e10.verify_collection(destination);self.assertFalse(checked['performance_sample'])
            self.assertEqual(len(checked['observations']),12);self.assertTrue(all(r['metrics'] is None for r in checked['observations']))
            self.assertEqual(sum(r['reason']=='not_started' for r in checked['observations']),11)
        with ExitStack() as stack:
            repo,destination,_,state,source,invoke=setup(stack)
            plan=e10.build_plan(**(OPTIONS|dict(mode='pilot',benchtime='1s')),family='accounting')
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            source.assert_not_called();self.assertEqual(state['benchmarks'],0)
            source.return_value=source.return_value|dict(tracked_dirty=True)
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke,operator_ready=True)
            self.assertEqual(state['benchmarks'],0)

    def test_resealed_wrong_result_and_wrong_inventory_kind_rejected(self):
        with ExitStack() as stack:
            _,root=fixture(stack)
            report=json.loads((root/'report.json').read_text('utf-8'));report['samples'][0]['result']['control']='forged'
            (root/'report.json').write_text(json.dumps(report),encoding='utf-8');resign(root)
            with self.assertRaisesRegex(ValueError,'saved result differs'):e10.verify_collection(root)
        with ExitStack() as stack:
            _,root=fixture(stack)
            manifest=json.loads((root/'manifest.json').read_text('utf-8'));manifest['kind']='e10_microbenchmark_inventory'
            (root/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
            # Match the checksums: kind dispatch must still reject this tree.
            (root/'SHA256SUMS').write_text(''.join(e10._sha(p)+'  '+p.name+'\n' for p in sorted(root.iterdir()) if p.name!='SHA256SUMS'),encoding='ascii')
            with self.assertRaisesRegex(ValueError,'manifest mismatch'):e10.verify_collection(root)

    def test_reader_pair_ids_family_separation_and_mixed_coverage(self):
        with ExitStack() as stack:
            repo,accounting=fixture(stack);_,policy=fixture(stack,family='policy')
            a,p=read_overhead(accounting),read_overhead(policy)
            self.assertEqual(a['benchmark_family'],'accounting');self.assertNotEqual(a['series_key'],p['series_key'])
            self.assertEqual(len({r['pair_id'] for r in a['observations']}),6)
            for pair in {r['pair_id'] for r in a['observations']}:
                self.assertEqual({r['control'] for r in a['observations'] if r['pair_id']==pair},{'full','lean'})
            report=publish_overheads([dict(root=accounting),dict(root=policy)],repo/'out')
            self.assertEqual(verify_analysis(repo/'out')['status'],'storage_only')
            tables=extract_tables(report);coverage=tables['coverage']['V08']
            self.assertEqual(coverage['incomplete_sections'],['fast_http'])
            self.assertEqual((coverage['microbenchmark'],coverage['lean_reference']),('observed','observed'))
            rows=[r for r in tables['tables']['V08'] if r['section']=='lean_reference' and r['plottable']]
            self.assertEqual(len(rows),12);self.assertTrue(all(r['algorithm']=='p2c_lif' for r in rows))
            self.assertFalse(report['h5_eligible']);self.assertFalse(report['research_results'])
            corrupt=deepcopy(report);corrupt['overheads'][0]['observations'][0]['pair_id']='forged'
            with self.assertRaises(ValueError):extract_tables(corrupt)

    def test_failed_accounting_keeps_slots_and_missing_coverage(self):
        with ExitStack() as stack:
            repo,root=fixture(stack,failed=True)
            report=publish_overheads([dict(root=root)],repo/'out');tables=extract_tables(report)
            rows=[r for r in tables['tables']['V08'] if r['section']=='lean_reference']
            self.assertEqual(len(rows),12);self.assertTrue(all(not r['plottable'] for r in rows))
            self.assertIn('lean_reference',tables['coverage']['V08']['incomplete_sections'])

    def test_renderer_separates_controls_and_enforces_smoke_label(self):
        with ExitStack() as stack:
            repo,root=fixture(stack);out=repo/'out';publish_overheads([dict(root=root)],out)
            catalog=render_figures(out,repo/'figures',data_label='SYNTHETIC TEST FIXTURE')
            entry=next(r for r in catalog['entries'] if r['id']=='V08')
            self.assertEqual(entry['status'],'rendered');self.assertEqual(entry['coverage']['incomplete_sections'],['fast_http','microbenchmark'])
            images=[name for name in entry['files'] if name.endswith(('.svg','.png'))]
            self.assertEqual(len(images),4);self.assertTrue(all(name.startswith('V08-lean-') for name in images))
            self.assertEqual(verify_figures(repo/'figures')['status'],'storage_only')
            svg='\n'.join(p.read_text('utf-8') for p in (repo/'figures').glob('V08-lean-*.svg'))
            self.assertIn('NOT PERFORMANCE ESTIMATE',svg);self.assertIn('full',svg);self.assertIn('lean',svg)
            self.assertIn('process CPU ns/op',svg)
