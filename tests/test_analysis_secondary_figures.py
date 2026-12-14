"""Known exploratory effect DTOs with explicit synthetic labels, not measurements."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from analysis.secondary import calculate_secondary,G3
from analysis.figure_data import extract_tables,PENDING
from analysis.figures import render_figures,verify_figures
from tests.test_analysis_secondary import batch,member
from tests.test_analysis_figures import report_fixture,write_artifact


def report_fixture_secondary():
    b=batch(rates=[.65,.85,1.05],registered=True);sat=dict(batch_id='synthetic_saturation_DTO',audit=dict(runs={}),blocks=[],run_calculations={})
    for alpha in (.65,.85,1.05):
        ids=[]
        for algorithm,variant in sorted(G3):
            run,calc,bound=member(2001,algorithm,variant,'E09','S3',alpha=alpha,rates=[.65,.85,1.05],registered=True)
            sat['run_calculations'][run]=calc;sat['audit']['runs'][run]=bound;ids.append(run)
        sat['blocks'].append(dict(cell_key=bound['canonical_job']['job']['cell_key'],block_id=2001,descriptive_attempt_selected=True,member_run_ids=ids))
    result=report_fixture();result['comparisons']={};result['batches']=[b,sat]
    result['fixture_kind']='synthetic_secondary_DTO_not_executed_batches'
    for item in result['batches']:
        item['audit'].update(gates=dict(schedule=dict(status='unknown',reasons=['synthetic_DTO_membership'])),
            attempts=[dict(attempt=1,block_index=i,state='observed',jobs=[dict(job_index=j,run_id=run,state='finished',verdict=None)
                for j,run in enumerate(block['member_run_ids'])]) for i,block in enumerate(item['blocks'])])
    result['secondary']=calculate_secondary(result['batches'],resamples=40)
    return result


class SecondaryFigureTests(unittest.TestCase):
    def test_exact_exploratory_tables_and_old_artifact_unavailability(self):
        report=report_fixture_secondary();before=deepcopy(report);data=extract_tables(report);self.assertEqual(report,before)
        self.assertEqual(set(PENDING),set());self.assertEqual(data['tables']['V08'],[]);self.assertEqual(len(data['tables']['V06']),9)
        rows=[r for r in data['tables']['V09'] if r['contrast']=='dae_single' and r['kind']=='aggregate']
        point=next(r for r in rows if r['endpoint']=='violation_difference')
        self.assertAlmostEqual(point['value'],-.1);self.assertAlmostEqual(point['ci_lower'],-.1)
        point=next(r for r in rows if r['endpoint']=='log_full_call_p99_ratio')
        self.assertAlmostEqual(point['value'],1/11);self.assertEqual(point['interval_name'],'full_call_duration_ns')
        self.assertEqual(point['nominal_n'],5);self.assertEqual(point['available_n'],5)
        missing=[r for r in data['tables']['V09'] if r['contrast']=='dae_no_age' and r['kind']=='aggregate']
        self.assertTrue(all(r['value'] is None and r['ci_lower'] is None for r in missing))
        old=extract_tables(report_fixture());self.assertEqual(old['tables']['V06'],[]);self.assertEqual(old['tables']['V09'],[])
        bad=deepcopy(report);bad['secondary']['scientific_eligibility_verified']=True
        with self.assertRaisesRegex(ValueError,'secondary calculation header'): extract_tables(bad)

    def test_repeatable_secondary_figures_keep_registered_grid_and_exploratory_ci_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,report_fixture_secondary())
            a=render_figures(source,parent/'a',data_label='SYNTHETIC TEST DATA');b=render_figures(source,parent/'b',data_label='SYNTHETIC TEST DATA')
            self.assertEqual(a,b)
            for p in (parent/'a').iterdir(): self.assertEqual(p.read_bytes(),(parent/'b'/p.name).read_bytes(),p.name)
            entries={e['id']:e for e in a['entries']}
            self.assertEqual(entries['V06']['status'],'rendered');self.assertEqual(entries['V09']['status'],'rendered')
            for vid in ('V06','V09'):
                path=next(parent/'a'/f for f in entries[vid]['files'] if f.endswith('.svg'));text=path.read_text('utf-8')
                self.assertIn('SYNTHETIC TEST DATA',text);self.assertIn('exploratory',text.lower());self.assertIn('normalized_config_sha256',text)
            self.assertIn('0.65',(parent/'a/V06-saturation.svg').read_text('utf-8'))
            self.assertIn('5/5',next(parent/'a'/f for f in entries['V09']['files'] if f.endswith('.svg')).read_text('utf-8'))
            self.assertEqual(verify_figures(parent/'a')['status'],'storage_only')


if __name__=='__main__': unittest.main()
