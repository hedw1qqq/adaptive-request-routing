"""Hand-calculated protocol2 cohorts; artificial data, no research results."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
import tempfile

from analysis.cohorts import nearest_rank,summarize_cohort

MS=1000000


def event(index,send,duration,*,outcome='success',native=10*MS):
    value=json.loads((Path(__file__).parent/'fixtures/contracts/client-valid.json').read_text('utf-8'))
    value.update(request_id='r:'+str(index),work_index=index,send_offset_ns=send,terminal_offset_ns=send+duration,
        duration_ns=duration,full_call_duration_ns=duration,outcome=outcome,
        native_http_duration_ms=None if native is None else native/MS,native_http_duration_ns=native,
        timing_null_reason='synthetic_missing' if native is None else None)
    if outcome!='success': value.update(status=None,error_code=outcome,replica_id=None)
    return value


def summary(rows,**options):
    return summarize_cohort(iter(rows),expected_run_id='synthetic_test_fixture',start_ns=100*MS,end_ns=200*MS,
                            sent_count=sum(100*MS<=r['send_offset_ns']<200*MS for r in rows),**options)


class CohortTests(unittest.TestCase):
    def test_functional_checker_refuses_output_inside_raw_before_reading(self):
        from tests.cohort_check import check
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaisesRegex(ValueError,'outside raw'): check(root,root/'calculation.json')
            self.assertFalse((root/'calculation.json').exists())

    def test_nearest_rank_is_exact_and_empty_remains_unknown(self):
        self.assertIsNone(nearest_rank([],99))
        self.assertEqual(nearest_rank([7],99),7)
        self.assertEqual(nearest_rank(list(reversed(range(1,101))),99),99)
        self.assertEqual(nearest_rank([1,2,3,4],50),2)
        with self.assertRaises(ValueError): nearest_rank(iter([1,2]),99,max_values=1)
        for values,p in [([True],99),([1.0],99),([-1],99),([1],0),([1],True),([1],100.1)]:
            with self.subTest(values=values,p=p),self.assertRaises(ValueError): nearest_rank(values,p)

    def test_send_cohort_includes_drain_and_completion_rate_uses_own_window(self):
        rows=[event(0,90*MS,20*MS),event(1,100*MS,10*MS),event(2,150*MS,110*MS),
              event(3,170*MS,20*MS,outcome='deadline'),event(4,200*MS,10*MS)]
        before=deepcopy(rows);result=summary(rows,planned_count=5)
        self.assertEqual(rows,before)
        self.assertEqual(result['counts'],dict(sent=3,terminal=3,success=2,error=1,slo_violations=2,planned=5,dropped=2))
        self.assertAlmostEqual(result['cohort_goodput_rps'],20)
        self.assertAlmostEqual(result['completion_throughput_rps'],30)
        self.assertAlmostEqual(result['completion_success_throughput_rps'],20)
        self.assertAlmostEqual(result['error_fraction'],1/3)
        self.assertAlmostEqual(result['slo_violation_fraction'],2/3)
        self.assertAlmostEqual(result['planned_demand_failure_fraction'],4/5)
        self.assertEqual(result['full_call_success']['p99_ns'],110*MS)
        self.assertEqual(result['full_call_terminal']['p50_ns'],20*MS)
        self.assertFalse(result['research_results'])
        self.assertFalse(result['supplied_send_count_verified'])

    def test_errors_remain_errors_even_without_native_timing(self):
        rows=[event(1,100*MS,30*MS,outcome='not_sent',native=None),event(2,140*MS,40*MS,outcome='deadline',native=None)]
        result=summary(rows)
        self.assertEqual(result['counts']['sent'],2)
        self.assertEqual(result['error_fraction'],1)
        self.assertEqual(result['slo_violation_fraction'],1)
        self.assertIsNone(result['full_call_success']['p99_ns'])
        self.assertEqual(result['full_call_success']['null_reason'],'empty_sample')
        self.assertIsNone(result['native_http_success']['p99_ns'])
        self.assertEqual(result['native_http_success']['null_reason'],'empty_successes')
        self.assertIsNone(result['counts']['dropped'])
        self.assertEqual(result['planned_null_reason'],'not_supplied')

    def test_missing_native_success_does_not_compute_a_biased_subset(self):
        result=summary([event(1,100*MS,10*MS),event(2,120*MS,20*MS,native=None)])
        self.assertEqual(result['native_http_success']['observed'],1)
        self.assertEqual(result['native_http_success']['missing'],1)
        self.assertIsNone(result['native_http_success']['p99_ns'])
        self.assertEqual(result['native_http_success']['null_reason'],'missing_success_native_timing')

    def test_empty_and_zero_denominators_are_explicit(self):
        result=summary([],planned_count=0)
        self.assertIsNone(result['error_fraction']);self.assertIsNone(result['slo_violation_fraction'])
        self.assertEqual(result['fraction_null_reason'],'zero_sent')
        self.assertEqual(result['actual_send_rate_rps'],0)
        self.assertIsNone(result['planned_demand_failure_fraction'])
        self.assertEqual(result['planned_null_reason'],'zero_planned')

    def test_slo_boundary_sensitivity_changes_only_compliance(self):
        rows=[event(i,100*MS+i,ns*MS) for i,ns in enumerate([98,99,100,101,102])]
        nominal=summary(rows);worst=summary(rows,sensitivity_role='treatment');best=summary(rows,sensitivity_role='comparator')
        self.assertEqual([r['counts']['slo_violations'] for r in (nominal,worst,best)],[2,4,1])
        self.assertEqual(nominal['full_call_success'],worst['full_call_success'])
        self.assertEqual(nominal['cohort_goodput_rps'],best['cohort_goodput_rps'])

    def test_bad_or_duplicate_rows_outside_cohort_are_not_hidden(self):
        row=event(1,0,10*MS)
        for mutation in ('duplicate_request','duplicate_index','foreign','fractional_ns','alias'):
            values=[deepcopy(row),event(2,100*MS,10*MS)]
            if mutation=='duplicate_request': values[1]['request_id']=row['request_id']
            elif mutation=='duplicate_index': values[1]['work_index']=row['work_index']
            elif mutation=='foreign': values[0]['run_id']='foreign'
            elif mutation=='fractional_ns': values[0]['send_offset_ns']=0.0
            else: values[0]['duration_ns']+=1
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): summary(values)

    def test_counts_limits_windows_and_roles_cannot_silently_change(self):
        rows=[event(1,100*MS,10*MS)]
        for changes in (dict(sent_count=2),dict(planned_count=0),dict(sent_count=True),dict(end_ns=100*MS),
                        dict(sensitivity_role='winner'),dict(max_events=0),dict(max_events=10000001)):
            options=dict(expected_run_id='synthetic_test_fixture',start_ns=100*MS,end_ns=200*MS,sent_count=1)|changes
            with self.subTest(changes=changes),self.assertRaises(ValueError): summarize_cohort(iter(rows),**options)
        with self.assertRaises(ValueError): summary(rows+ [event(2,130*MS,10*MS)],max_events=1)


if __name__=='__main__': unittest.main()
