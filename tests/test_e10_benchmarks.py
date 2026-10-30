"""Known Go-output fixtures, not performance observations."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import e10_benchmarks as e10
from scripts.build_provenance import ProvenanceError
from scripts.e10_benchmarks import build_plan, parse_sample


def output(metrics=None, *, goos='linux', row='p2c_lif/N4/C64-4'):
    if metrics is None:
        metrics='100 ns/op 80 cpu-ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op'
    return (f'goos: {goos}\ngoarch: amd64\npkg: github.com/hedw1qqq/adaptive-request-routing/routing\n'
        f'cpu: fixture CPU\nBenchmarkE10Cycle/{row} 1000 {metrics}\nPASS\n'
        'ok\tgithub.com/hedw1qqq/adaptive-request-routing/routing\t0.012s\n').encode()


class E10ParsingTests(unittest.TestCase):
    def parse(self, data, **options):
        return parse_sample(data,policy='p2c_lif',n=4,concurrency=64,gomaxprocs=4,
            goos=options.get('goos','linux'),goarch='amd64')

    def test_exact_identity_and_units_are_preserved(self):
        row=self.parse(output())
        self.assertEqual(row['iterations'],1000)
        self.assertEqual(row['metrics'],{'ns/op':100.0,'cpu-ns/op':80.0,'pick-wait-ns/op':3.0,'B/op':32.0,'allocs/op':1.0})
        self.assertEqual(row['policy'],'p2c_lif')
        self.assertEqual((row['n'],row['concurrency'],row['gomaxprocs']),(4,64,4))

    def test_metric_order_and_scientific_notation(self):
        row=self.parse(output('1 allocs/op 3 pick-wait-ns/op 32 B/op 8e1 cpu-ns/op 1e2 ns/op'))
        self.assertEqual(row['metrics']['ns/op'],100)

    def test_go_omits_suffix_at_gomaxprocs_one(self):
        row=parse_sample(output(row='p2c_lif/N4/C64'),policy='p2c_lif',n=4,concurrency=64,gomaxprocs=1,goos='linux',goarch='amd64')
        self.assertEqual(row['gomaxprocs'],1)

    def test_unsupported_cpu_is_absent_not_zero(self):
        row=self.parse(output('100 ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op',goos='windows'),goos='windows')
        self.assertNotIn('cpu-ns/op',row['metrics'])

    def test_wrong_identity_and_suffix_rejected(self):
        for row in ('p2c_dae/N4/C64-4','p2c_lif/N32/C64-4','p2c_lif/N4/C1-4','p2c_lif/N4/C64-8','p2c_lif/N4/C64'):
            with self.subTest(row=row),self.assertRaises(ValueError):self.parse(output(row=row))

    def test_missing_duplicate_unknown_units_and_nonfinite_rejected(self):
        bad=['100 ns/op 80 cpu-ns/op 32 B/op 1 allocs/op',
            '100 ns/op 80 cpu-ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op 1 ns/op',
            '100 ns/op 80 cpu-ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op 1 ms/op']
        for scalar in ('NaN','Inf','-Inf','-1','1e999'):
            bad.append(f'{scalar} ns/op 80 cpu-ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op')
        for metrics in bad:
            with self.subTest(metrics=metrics),self.assertRaises(ValueError):self.parse(output(metrics))

    def test_cpu_presence_matches_platform(self):
        with self.assertRaises(ValueError):self.parse(output('100 ns/op 3 pick-wait-ns/op 32 B/op 1 allocs/op'))
        with self.assertRaises(ValueError):self.parse(output(goos='windows'),goos='windows')

    def test_headers_pass_framing_iterations_and_duplicate_rows(self):
        data=output()
        bad=[data.replace(b'goos: linux',b'goos: windows'),data.replace(b'goarch: amd64',b'goarch: arm64'),
            data.replace(b'/routing\n',b'/other\n'),data.replace(b'PASS\n',b'FAIL\n'),
            data.replace(b' 1000 ',b' 0 '),data.replace(b' 1000 ',b' 1.2 '),data.replace(b' 1000 ',b' True '),
            data+data,data.replace(b'goos: linux\n',b''),data.replace(b'PASS\n',b''),data[:60],data+b'unknown trailer\n',b'\xff']
        for index,raw in enumerate(bad):
            with self.subTest(case=index),self.assertRaises(ValueError):self.parse(raw)

    def test_input_bound(self):
        with self.assertRaises(ValueError):self.parse(b'x'*(65536+1))

    def test_accounting_controls_cannot_be_read_as_policy_samples(self):
        for kind in ('full','lean'):
            data=output(row=f'{kind}/N4/C64-4').replace(b'BenchmarkE10Cycle/',b'BenchmarkE10Accounting/')
            with self.subTest(kind=kind),self.assertRaises(ValueError):self.parse(data)
            with self.subTest(extra=kind),self.assertRaises(ValueError):self.parse(output()+data)


class E10PlanTests(unittest.TestCase):
    def test_pilot_is_separate_from_formal_ten_repeat_matrix(self):
        options=dict(mode='pilot',repeats=2,benchtime='1s',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        plan=build_plan(**options);self.assertEqual(len(plan['jobs']),36);self.assertTrue(plan['measurement_requested'])
        self.assertEqual(plan['mode'],'pilot');self.assertFalse(plan['research_results'])
        with self.assertRaises(ValueError):build_plan(**(options|{'repeats':4}))
        with self.assertRaises(ValueError):build_plan(**(options|{'mode':'measurement'}))
    def test_smoke_has_all_18_cells_and_no_performance_claim(self):
        plan=build_plan(mode='functional_smoke',repeats=1,benchtime='1x',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        jobs=plan['jobs'];self.assertEqual(len(jobs),18)
        self.assertEqual({(j['policy'],j['n'],j['concurrency']) for j in jobs},
            {(p,n,c) for p in ('p2c_lif','p2c_peak_ewma','p2c_dae') for n in (4,32,128) for c in (1,64)})
        self.assertFalse(plan['measurement_requested']);self.assertFalse(plan['research_results'])

    def test_ten_independent_balanced_blocks_deterministic_order(self):
        options=dict(mode='measurement',repeats=10,benchtime='1s',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        plan=build_plan(**options);self.assertEqual(plan,build_plan(**options));self.assertEqual(len(plan['jobs']),180)
        self.assertEqual(len({j['sample_id'] for j in plan['jobs']}),180)
        for block in range(1,11):
            rows=[j for j in plan['jobs'] if j['block']==block]
            self.assertEqual(len(rows),18);self.assertEqual(len({(j['policy'],j['n'],j['concurrency']) for j in rows}),18)
        self.assertNotEqual(plan['jobs'],build_plan(**(options|{'order_seed':91002}))['jobs'])

    def test_invalid_plan_rejected_before_execution(self):
        base=dict(mode='functional_smoke',repeats=1,benchtime='1x',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        for change in ({'mode':'unknown'},{'repeats':True},{'repeats':10},{'benchtime':'1s'},
            {'gomaxprocs':0},{'gomaxprocs':True},{'order_seed':True},{'cpus':[]},{'cpus':[0,0]},{'cpus':[True]},
            {'mode':'measurement','repeats':10,'benchtime':'1x'},{'mode':'measurement','repeats':10,'benchtime':'61s'}):
            with self.subTest(change=change),self.assertRaises(ValueError):build_plan(**(base|change))


class E10CollectionTests(unittest.TestCase):
    def setup_fixture(self, stack):
        repo=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (repo/'experiment-data').mkdir()
        (repo/'toolchain.lock.json').write_text('{"go":"1.27.2","target":"linux/amd64"}',encoding='utf-8')
        state={'cpus':{0,1,2,3,4},'benchmarks':0,'failure':False}
        stack.enter_context(patch.object(e10.sys,'platform','linux'))
        stack.enter_context(patch.object(e10.os,'sched_getaffinity',create=True,side_effect=lambda _:set(state['cpus'])))
        stack.enter_context(patch.object(e10.os,'sched_setaffinity',create=True,side_effect=lambda _,value:state.update(cpus=set(value))))
        stack.enter_context(patch.object(e10.shutil,'which',return_value=sys.executable))
        snapshot={'commit':'a'*40,'tracked_dirty':False,'files':[],'source_verified':False}
        source=stack.enter_context(patch.object(e10,'source_snapshot',return_value=snapshot))
        def invoke(argv,**options):
            if argv[1]=='env':raw=b'{"GOVERSION":"go1.27.2","GOOS":"linux","GOARCH":"amd64","CGO_ENABLED":"0"}'
            elif argv[1]=='version':raw=b'go version go1.27.2 linux/amd64\n'
            else:
                self.assertEqual(argv[1:3],['test','./routing']);self.assertIn('-count=1',argv);self.assertIn('-run=^$',argv)
                state['benchmarks']+=1
                selection=next(v[len('-bench='):] for v in argv if v.startswith('-bench='))
                matched=re.fullmatch(r'\^BenchmarkE10Cycle\$/\^(p2c_lif|p2c_peak_ewma|p2c_dae)\$/\^N(4|32|128)\$/\^C(1|64)\$',selection)
                self.assertIsNotNone(matched)
                policy,n,c=matched.groups();raw=output(row=f'{policy}/N{n}/C{c}-4')
            prefix=options['evidence_prefix']
            Path(str(prefix)+'.stdout').write_bytes(raw);Path(str(prefix)+'.stderr').write_bytes(b'')
            if state['failure'] and argv[1]=='test':
                error=ProvenanceError('fixture nonzero exit');error.returncode=7;raise error
            return raw,b''
        plan=build_plan(mode='functional_smoke',repeats=1,benchtime='1x',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
        return repo,repo/'experiment-data/overhead/e10_fixture',plan,state,source,invoke

    def test_all_cells_retained_with_hashes_and_no_performance_claim(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            result=e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual(state['benchmarks'],18);self.assertEqual(state['cpus'],{0,1,2,3,4})
            self.assertTrue(result['quality_verified']);self.assertTrue(result['affinity_restored']);self.assertFalse(result['performance_sample'])
            self.assertTrue(all(s['exit_code']==0 for s in result['samples']))
            manifest=json.loads((destination/'manifest.json').read_text('utf-8'))
            for entry in manifest['files']:
                raw=(destination/entry['path']).read_bytes();self.assertEqual(len(raw),entry['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),entry['sha256'])
            checked=e10.verify_collection(destination);self.assertEqual(len(checked['observations']),18)
            self.assertTrue(all(r['available'] for r in checked['observations']));self.assertFalse(checked['performance_sample'])
            before=(destination/'SHA256SUMS').read_bytes()
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual((destination/'SHA256SUMS').read_bytes(),before)

    def test_nonzero_attempt_preserved_and_stops_without_retry(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack);state['failure']=True
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            result=json.loads((destination/'report.json').read_text('utf-8'))
            self.assertFalse(result['quality_verified']);self.assertFalse(result['performance_sample']);self.assertEqual(state['benchmarks'],1)
            self.assertEqual(result['samples'][0]['exit_code'],7)
            self.assertTrue((destination/'e10_0001.stdout').read_bytes());self.assertTrue((destination/'manifest.json').is_file())
            self.assertEqual(state['cpus'],{0,1,2,3,4})
            checked=e10.verify_collection(destination);self.assertFalse(checked['quality_verified']);self.assertTrue(all(not r['available'] for r in checked['observations']))

    def test_source_change_stops_after_one_sample(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            original=source.return_value;source.side_effect=[original,original,original|{'commit':'b'*40}]
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            result=json.loads((destination/'report.json').read_text('utf-8'))
            self.assertEqual(state['benchmarks'],1);self.assertFalse(result['quality_verified']);self.assertIn('source changed',result['failure_reason'])

    def test_retention_failure_keeps_unsealed_attempt_and_marks_failed(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            stack.enter_context(patch.object(e10,'MAX_BYTES',100))
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertFalse(destination.exists());stages=list(destination.parent.glob('.e10-stage-*'));self.assertEqual(len(stages),1)
            report=json.loads((stages[0]/'report.json').read_text('utf-8'))
            self.assertEqual(report['status'],'failed_retention');self.assertFalse(report['quality_verified']);self.assertFalse(report['performance_sample'])
            self.assertEqual(len(list(stages[0].glob('e10_*.stdout'))),18)

    def test_measured_group_requires_readiness_before_commands(self):
        with ExitStack() as stack:
            repo,destination,_,state,source,invoke=self.setup_fixture(stack)
            plan=build_plan(mode='measurement',repeats=10,benchtime='1s',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
            with self.assertRaises(ValueError):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertFalse(destination.exists());self.assertEqual(state['benchmarks'],0);source.assert_not_called()
            pilot=build_plan(mode='pilot',repeats=1,benchtime='1s',order_seed=91001,gomaxprocs=4,cpus=[0,1,2,3])
            with self.assertRaises(ValueError):e10.collect(pilot,destination,repo=repo,invoke=invoke)
            self.assertEqual(state['benchmarks'],0);source.assert_not_called()

    def test_raw_tamper_and_resealed_forged_summary_are_rejected(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            e10.collect(plan,destination,repo=repo,invoke=invoke)
            raw=destination/'e10_0001.stdout';original=raw.read_bytes();raw.write_bytes(original.replace(b'100 ns/op',b'999 ns/op'))
            with self.assertRaises(ValueError):e10.verify_collection(destination)
            raw.write_bytes(original)
            report=json.loads((destination/'report.json').read_text('utf-8'));report['samples'][0]['result']['metrics']['ns/op']=999
            (destination/'report.json').write_text(json.dumps(report),encoding='utf-8')
            (destination/'manifest.json').unlink();(destination/'SHA256SUMS').unlink();e10._seal(destination)
            with self.assertRaisesRegex(ValueError,'saved result differs'):e10.verify_collection(destination)

    def test_float_block_cannot_replace_integer_after_reseal(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            e10.collect(plan,destination,repo=repo,invoke=invoke)
            saved=json.loads((destination/'plan.json').read_text('utf-8'));saved['jobs'][0]['block']=1.0
            (destination/'plan.json').write_text(json.dumps(saved),encoding='utf-8')
            (destination/'manifest.json').unlink();(destination/'SHA256SUMS').unlink();e10._seal(destination)
            with self.assertRaisesRegex(ValueError,'plan differs'):e10.verify_collection(destination)

    def test_destination_cannot_be_nested_in_existing_calibration_raw(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            raw=repo/'experiment-data/calibration/retained';raw.mkdir(parents=True);(raw/'raw.txt').write_bytes(b'immutable')
            with self.assertRaises(ValueError):e10.collect(plan,raw/'e10_bad',repo=repo,invoke=invoke)
            self.assertEqual(list(raw.iterdir()),[raw/'raw.txt']);source.assert_not_called()

    def test_unsupported_native_filesystem_rejected_before_go_jobs(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            stack.enter_context(patch.object(e10,'_probe_publication',side_effect=OSError(22,'unsupported fixture FS')))
            with self.assertRaisesRegex(ValueError,'publication unavailable'):e10.collect(plan,destination,repo=repo,invoke=invoke)
            self.assertEqual(state['benchmarks'],0);self.assertFalse(destination.exists());source.assert_not_called()

    def test_explicit_windows_publisher_preserves_closed_artifact(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack);calls=[]
            def publish(stage,target):
                calls.append((stage,target));e10.verify_collection(stage);e10.publish_directory(stage,target)
            probe=json.dumps(dict(status='native_no_replace_supported',python=e10.platform.python_version())).encode()
            factory=stack.enter_context(patch.object(e10,'_windows_publisher',return_value=(publish,{'mode':'windows_native_helper'},probe,b'')))
            result=e10.collect(plan,destination,repo=repo,invoke=invoke,publication_python='fixture.exe')
            self.assertTrue(result['quality_verified']);self.assertEqual(len(calls),1);factory.assert_called_once()
            self.assertTrue(e10.verify_collection(destination)['quality_verified'])

    @unittest.skipUnless(e10.os.name=='nt','native Windows helper contract')
    def test_native_helper_moves_only_verified_owned_stage_without_overwrite(self):
        with ExitStack() as stack:
            repo,destination,plan,state,source,invoke=self.setup_fixture(stack)
            e10.collect(plan,destination,repo=repo,invoke=invoke)
            stage=destination.with_name('.e10-stage-fixture');destination.rename(stage)
            stack.enter_context(patch.object(e10,'ROOT',repo))
            result=e10.publish_staged(stage,destination);self.assertEqual(result['status'],'published_native_no_replace')
            with self.assertRaises(ValueError):e10.publish_staged(stage,destination)
            with self.assertRaises(ValueError):e10.publication_probe(repo/'foreign')


if __name__=='__main__':unittest.main()
