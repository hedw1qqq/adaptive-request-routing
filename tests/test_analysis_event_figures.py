"""Exact event tables and fresh-raw rendering; explicitly synthetic evidence only."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import tempfile
import unittest

from analysis.figure_data import extract_tables
from analysis.figures import render_figures,verify_figures
from analysis.run_inputs import analyze_run
from tests.primary_raw_fixture import primary_raw
from tests.test_analysis_event_series import data,calculate,MS,NS
from tests.test_analysis_figures import report_fixture,write_artifact


class EventFigureTests(unittest.TestCase):
    def test_all_errors_with_event_bands_do_not_draw_latency_or_ecdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);report=report_fixture();report['comparisons']={}
            cfg,load,clients,routers=data(outcomes=('deadline','deadline','deadline'))
            series=calculate(cfg,load,clients,routers)
            series['boundaries']=[dict(event_id='synthetic_band',kind='conditional_test_interval',start_lower_ns=NS,start_upper_ns=2*NS)]
            for calculation in report['batches'][0]['run_calculations'].values():
                calculation.update(event_series=series,measurement=None,transitions=None)
            source=parent/'analysis';write_artifact(source,report)
            catalog=render_figures(source,parent/'figures',data_label='SYNTHETIC TEST DATA')
            entries={e['id']:e for e in catalog['entries']}
            self.assertEqual(entries['V05']['status'],'table_only')
            for name in entries['V03']['files']:
                if name.endswith('.svg'):
                    self.assertIn('No successful latency observations',(parent/'figures'/name).read_text('utf-8'))

    def test_grouped_cdf_error_mass_classes_and_missing_inputs(self):
        report=report_fixture();run,calculation=next(iter(report['batches'][0]['run_calculations'].items()))
        cfg,load,clients,routers=data((0,NS,2*NS,3*NS),(10*MS,10*MS,110*MS,2500*MS),
            ('success','success','success','deadline'))
        cfg['workload'].update(distribution='mixture',short_ms=5,long_ms=105,long_fraction=.05)
        clients[2]['work_class']=clients[3]['work_class']='long'
        calculation['resolution']['config']=cfg;calculation['event_series']=calculate(cfg,load,clients,routers)
        before=deepcopy(report);tables=extract_tables(report)['tables'];self.assertEqual(report,before)
        cdf=[r for r in tables['V05'] if r['run_id']==run and r['work_class']=='all']
        self.assertEqual([r['count'] for r in cdf],[2,1]);self.assertEqual([r['cumulative_count'] for r in cdf],[2,3])
        self.assertAlmostEqual(cdf[0]['ecdf'],2/3);self.assertAlmostEqual(cdf[0]['ccdf'],1/3)
        self.assertEqual((cdf[-1]['ecdf'],cdf[-1]['ccdf'],cdf[-1]['error_fraction']),(1,0,.25))
        self.assertTrue(all(r['show_class'] for r in tables['V05']))
        self.assertEqual(tables['V03'][0]['full_call_p99_ms'],110)
        self.assertTrue(all(r['candidate_inflight_mean'] is None for r in tables['V04']))
        self.assertEqual(tables['V04'][0]['selection_share'],1)
        bad=deepcopy(report);next(iter(bad['batches'][0]['run_calculations'].values()))['event_series']['distributions'][0]['histogram'][0][1]=1
        with self.assertRaisesRegex(ValueError,'histogram omits'): extract_tables(bad)
        self.assertEqual(extract_tables(report_fixture())['tables']['V03'],[])
        calculation['event_series']['distributions'][0].update(histogram=None,null_reason='distinct_duration_budget_exceeded')
        row=next(r for r in extract_tables(report)['tables']['V05'] if r['run_id']==run and r['work_class']=='all')
        self.assertIsNone(row['duration_ns']);self.assertEqual(row['success'],3)
        self.assertEqual(row['null_reason'],'distinct_duration_budget_exceeded')

    def test_fresh_raw_to_repeatable_figures_preserves_masks_and_conditional_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';primary_raw(raw,'E05a');calculation=analyze_run(raw)
            run=calculation['verification']['run_id'];report=report_fixture();report['comparisons']={}
            report['fixture_kind']='synthetic_raw_to_dto_not_a_verified_batch'
            report['batches']=[dict(batch_id='synthetic_event_figure_fixture',
                blocks=[dict(descriptive_attempt_selected=True,member_run_ids=[run])],run_calculations={run:calculation},
                audit=dict(gates=dict(schedule=dict(status='unknown',reasons=['synthetic_DTO_membership'])),
                    runs={run:dict(retained=True,verification=calculation['verification'])},
                    attempts=[dict(attempt=1,block_index=0,state='observed',
                        jobs=[dict(job_index=0,run_id=run,state='finished',verdict=None)])]))]
            source=parent/'analysis';write_artifact(source,report)
            first=render_figures(source,parent/'first',data_label='SYNTHETIC TEST DATA')
            second=render_figures(source,parent/'second',data_label='SYNTHETIC TEST DATA')
            self.assertEqual(first,second)
            for path in (parent/'first').iterdir(): self.assertEqual(path.read_bytes(),(parent/'second'/path.name).read_bytes(),path.name)
            catalog={e['id']:e for e in first['entries']}
            for vid in ('V03','V04','V05'):
                self.assertEqual(catalog[vid]['status'],'rendered')
                svg=next(parent/'first'/name for name in catalog[vid]['files'] if name.endswith('.svg'))
                content=svg.read_text('utf-8');self.assertIn('SYNTHETIC TEST DATA',content)
                self.assertIn('normalized_config_sha256',content)
            svg=next(parent/'first'/n for n in catalog['V04']['files'] if n.endswith('.svg'))
            self.assertIn('No observations',svg.read_text('utf-8'))
            svg=next(parent/'first'/n for n in catalog['V03']['files'] if n.endswith('.svg'))
            self.assertIn('conditional',svg.read_text('utf-8'));self.assertIn('not averaged',svg.read_text('utf-8'))
            with (parent/'first/V05.csv').open(newline='',encoding='utf-8') as stream: rows=list(csv.DictReader(stream))
            all_rows=[r for r in rows if r['work_class']=='all']
            self.assertEqual(sum(int(r['count']) for r in all_rows),300)
            self.assertEqual(all_rows[-1]['ecdf'],'1.0')
            tables=json.loads((parent/'first/tables.json').read_bytes())['tables']
            self.assertEqual(len(tables['V03']),68);self.assertEqual(len(tables['V04']),240)
            self.assertEqual(verify_figures(parent/'first')['status'],'storage_only')
            self.assertEqual(analyze_run(raw)['input_inventory_sha256'],calculation['input_inventory_sha256'])


if __name__=='__main__': unittest.main()
