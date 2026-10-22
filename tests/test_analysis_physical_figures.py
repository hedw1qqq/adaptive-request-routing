"""Known class/queue DTO visualization, never a measured performance comparison."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from analysis.physical_classes import class_diagnostics
from analysis.cohorts import summarize_cohort
from analysis.event_series import event_series
from analysis.figure_data import extract_tables
from analysis.figures import render_figures,verify_figures
from tests.test_analysis_physical_classes import records,NS
from tests.test_analysis_figures import report_fixture,write_artifact


def class_report():
    cfg,clients,routers,physical=records();run='synthetic_test_fixture'
    load=dict(start_rate_rps=1,stages=[dict(duration_ms=4000,target_rate_rps=1)])
    report=report_fixture();report['comparisons']={};report['fixture_kind']='known_class_DTO_not_executed_batch'
    calculation=dict(status='descriptive_calculated',input_inventory_sha256='a'*64,
        resolution=dict(config=cfg,load_plan=load),transitions=None,
        measurement=summarize_cohort(clients,expected_run_id=run,start_ns=0,end_ns=4*NS,sent_count=4),
        event_series=event_series(clients,routers,[],expected_run_id=run,config=cfg,load=load,start_ns=0,end_ns=4*NS),
        physical_classes=class_diagnostics(clients,routers,physical,config=cfg,run_id=run,start_ns=0,end_ns=4*NS))
    report['batches']=[dict(batch_id='known_class_DTO',blocks=[dict(descriptive_attempt_selected=True,member_run_ids=[run])],
        run_calculations={run:calculation},audit=dict(gates=dict(schedule=dict(status='unknown',reasons=['controlled_DTO_membership'])),
            runs={run:dict(retained=True,verification=None)},attempts=[dict(attempt=1,block_index=0,state='observed',
                jobs=[dict(job_index=0,run_id=run,state='finished',verdict=None)])]))]
    return report


class PhysicalFigureTests(unittest.TestCase):
    def test_class_rows_do_not_become_ecdf_samples_or_utilization(self):
        report=class_report();before=deepcopy(report);tables=extract_tables(report)['tables'];self.assertEqual(report,before)
        rows=[r for r in tables['V05'] if r.get('kind')=='physical_class'];self.assertEqual(len(rows),2)
        short,long=rows
        self.assertFalse(short['show_class']);self.assertIsNone(short['duration_ns'])
        self.assertEqual(short['physical_not_started'],1);self.assertEqual(long['queue_p99_ms'],4)
        self.assertAlmostEqual(long['cohort_service_time_share'],29/30)
        self.assertEqual(long['overall_slo_violation_fraction'],.75)
        self.assertEqual(long['nominal_observed_exposure_fraction'],.5)
        ecdf=[r for r in tables['V05'] if r.get('kind')=='client_ecdf' and r['work_class']=='all']
        self.assertEqual(sum(r['count'] for r in ecdf),2)
        bad=deepcopy(report);bad['batches'][0]['run_calculations']['synthetic_test_fixture']['physical_classes']['time_alignment_verified']=True
        with self.assertRaisesRegex(ValueError,'physical class calculation header'): extract_tables(bad)
        self.assertFalse(any(r.get('kind')=='physical_class' for r in extract_tables(report_fixture())['tables']['V05']))

    def test_physical_panels_and_client_ecdf_coexist_with_explicit_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);source=parent/'analysis';write_artifact(source,class_report())
            catalog=render_figures(source,parent/'figures',data_label='SYNTHETIC TEST DATA')
            entry=next(e for e in catalog['entries'] if e['id']=='V05');self.assertEqual(entry['status'],'rendered')
            names=[name for name in entry['files'] if name.endswith('.svg')]
            self.assertEqual(len(names),4)
            physical=next(name for name in names if name.startswith('V05-physical-'))
            text=(parent/'figures'/physical).read_text('utf-8')
            for phrase in ('SYNTHETIC TEST DATA','not time-window utilization','non-started stages stay null','no request-level CI','configured target exposure','n=1'):
                self.assertIn(phrase,text)
            self.assertEqual(verify_figures(parent/'figures')['status'],'storage_only')


if __name__=='__main__': unittest.main()
