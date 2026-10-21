"""Known artificial paired effects and primary rule boundaries; never study data."""
from copy import deepcopy
import json
import math
from pathlib import Path
import unittest

from analysis.cohorts import summarize_cohort
from analysis.contrasts import check_pair_configurations,paired_effects,contrast_summary
from tests.test_analysis_cohorts import event,MS


def cohort(run,*,n=2,errors=0,late=0,native=10*MS,width=5000*MS):
    rows=[]
    for i in range(n):
        value=event(i,i,110*MS if errors<=i<errors+late else 10*MS,
                    outcome='deadline' if i<errors else 'success',native=native)
        value['run_id']=run;rows.append(value)
    return summarize_cohort(iter(rows),expected_run_id=run,start_ns=0,end_ns=width,sent_count=n)


def configurations(hypothesis):
    treatment=json.loads((Path(__file__).parent/'fixtures/contracts/config-valid.json').read_text('utf-8'))
    treatment['scenario']='E01' if hypothesis=='H2' else 'E05a'
    comparator=deepcopy(treatment)
    if hypothesis=='H3':
        comparator.update(algorithm='p2c_peak_ewma',policy=dict(tau_ms=5000,epsilon=.02,beta=0))
    else: comparator.update(variant='no_age',policy=comparator['policy']|dict(beta=0))
    return treatment,comparator


class ContrastTests(unittest.TestCase):
    def test_primary_configuration_roles_and_beta_only_comparison(self):
        for hypothesis in ('H1','H2','H3'):
            t,c=configurations(hypothesis);before=deepcopy((t,c))
            result=check_pair_configurations(hypothesis,t,c)
            self.assertTrue(result['configuration_agreement']);self.assertFalse(result['source_verified'])
            self.assertEqual((t,c),before)
        for mutation in ('seed','tau','deadline','role','scenario'):
            t,c=configurations('H1')
            if mutation=='seed': c['seeds']['routing']+=1
            elif mutation=='tau': c['policy']['tau_slow_ms']=6000
            elif mutation=='deadline': c['deadlines']['router_ms']=1900
            elif mutation=='role': c['variant']='default';c['policy']['beta']=.5
            else: c['scenario']='E01'
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): check_pair_configurations('H1',t,c)

    def test_fractions_use_integer_cross_products_and_goodput_is_log_ratio(self):
        t=cohort('t',n=200,errors=20);c=cohort('c',n=200,errors=19)
        result=paired_effects(2001,t,c,native_error_bound_ns=0)
        self.assertEqual(result['block']['effects']['error_difference']['value'],.005)
        self.assertAlmostEqual(result['block']['effects']['log_goodput_ratio']['value'],math.log(180/181))
        self.assertFalse(result['pair_identity_verified']);self.assertFalse(result['research_results'])

    def test_native_nominal_conservative_and_near_unit_accuracy(self):
        result=paired_effects(2001,cohort('t',native=10*MS),cohort('c',native=10*MS),native_error_bound_ns=MS)
        self.assertEqual(result['block']['effects']['log_native_ratio']['value'],0)
        self.assertAlmostEqual(result['block']['effects']['log_native_conservative_ratio']['value'],math.log(11/9))
        near=paired_effects(2001,cohort('t',native=1000000000001),cohort('c',native=1000000000000))
        self.assertAlmostEqual(near['block']['effects']['log_native_ratio']['value'],math.log1p(1e-12),places=24)

    def test_missing_zero_and_nonpositive_denominator_are_not_replaced(self):
        for mutation in ('missing','zero','denominator','unknown_bound','all_errors'):
            t=cohort('t');c=cohort('c');bound=0
            if mutation=='missing': t=cohort('t',native=None)
            elif mutation=='zero': t=cohort('t',native=0)
            elif mutation=='denominator': bound=10*MS
            elif mutation=='unknown_bound': bound=None
            else: t=cohort('t',errors=2)
            effects=paired_effects(2001,t,c,native_error_bound_ns=bound)['block']['effects']
            key='log_native_conservative_ratio'
            self.assertIsNone(effects[key]['value']);self.assertIsNotNone(effects[key]['reason'])
            if mutation=='all_errors': self.assertIsNone(effects['log_goodput_ratio']['value'])

    def test_numeric_h1_rule_and_unverified_scientific_conclusion(self):
        pairs=[paired_effects(b,cohort('t'+str(b)),cohort('c'+str(b),late=2)) for b in range(2001,2011)]
        result=contrast_summary('H1',pairs,resamples=20)
        self.assertTrue(result['numeric_rule_satisfied'])
        self.assertTrue(result['practical_effect_threshold_exceeded'])
        self.assertIsNone(result['scientific_conclusion']);self.assertFalse(result['h1_eligible'])

    def test_h3_window_and_practical_threshold_are_separate_from_numeric_rule(self):
        pair=paired_effects(2001,cohort('t',width=60000*MS),cohort('c',late=2,width=60000*MS))
        self.assertTrue(contrast_summary('H3',[pair],resamples=4)['numeric_rule_satisfied'])
        small=paired_effects(2001,cohort('t',n=200),cohort('c',n=200,late=1))
        summary=contrast_summary('H1',[small],resamples=4)
        self.assertTrue(summary['numeric_rule_satisfied'])
        self.assertFalse(summary['practical_effect_threshold_exceeded'])

    def test_error_guard_exact_boundary_is_inclusive(self):
        pair=paired_effects(2001,cohort('t',n=200,errors=20,width=300000*MS),
            cohort('c',n=200,errors=19,width=300000*MS),native_error_bound_ns=0)
        self.assertTrue(contrast_summary('H2',[pair],resamples=4)['criteria']['error_guard']['satisfied'])

    def test_quantization_variant_and_unavailable_empty_sample_remain_explicit(self):
        values=[]
        for role in ('treatment','comparator'):
            row=event(0,0,100*MS);row['run_id']=role
            values.append(summarize_cohort([row],expected_run_id=role,start_ns=0,end_ns=5000*MS,
                sent_count=1,sensitivity_role=role))
        pair=paired_effects(2001,*values)
        result=contrast_summary('H1',[pair],resamples=4)
        self.assertEqual(result['analysis_variant'],'full_call_quantization')
        self.assertFalse(result['numeric_rule_satisfied'])
        self.assertIsNone(contrast_summary('H2',[],resamples=4)['numeric_rule_satisfied'])

    def test_forged_version_headers_are_not_accepted_as_calculations(self):
        t=cohort('t');c=cohort('c');t['schema_version']=True
        with self.assertRaises(ValueError): paired_effects(2001,t,c)
        pair=paired_effects(2001,cohort('t'),cohort('c'));pair['protocol_version']=3
        with self.assertRaises(ValueError): contrast_summary('H1',[pair],resamples=4)

    def test_h2_strict_five_percent_boundary_and_conservative_guard(self):
        for native,bound,expected in ((10500000,0,False),(10000000,0,True),(10000000,None,None),(10000000,MS,False)):
            pairs=[paired_effects(b,cohort('t'+str(b),native=native,width=300000*MS),
                cohort('c'+str(b),width=300000*MS),native_error_bound_ns=bound) for b in range(2001,2011)]
            result=contrast_summary('H2',pairs,resamples=20)
            with self.subTest(native=native,bound=bound): self.assertIs(result['numeric_rule_satisfied'],expected)

    def test_guard_equalities_are_inclusive_but_superiority_zero_is_not(self):
        pairs=[paired_effects(2001,cohort('t',n=100,errors=2),cohort('c',n=100))]
        result=contrast_summary('H1',pairs,resamples=4)
        self.assertTrue(result['criteria']['goodput_guard']['satisfied'])
        self.assertFalse(result['criteria']['error_guard']['satisfied'])
        same=contrast_summary('H1',[paired_effects(2001,cohort('t'),cohort('c'))],resamples=4)
        self.assertFalse(same['criteria']['primary']['satisfied'])

    def test_window_slo_identity_and_primary_width_mismatch_rejected(self):
        for mutation in ('same_id','width','slo','sensitivity','count','native_subset','full_interval','full_sample'):
            t=cohort('t');c=cohort('c')
            if mutation=='same_id': c['run_id']='t'
            elif mutation=='width': c['window']['end_ns']+=1
            elif mutation=='slo': c['slo_ns']+=1
            elif mutation=='sensitivity': c['sensitivity_role']='treatment'
            elif mutation=='count': c['counts']['terminal']+=1
            elif mutation=='native_subset': c['native_http_success']['missing']=1
            elif mutation=='full_interval': c['full_call_success']['interval_name']='native_http_duration_ns'
            else: c['full_call_terminal']['n']+=1
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): paired_effects(2001,t,c)
        pair=paired_effects(2001,cohort('t'),cohort('c'))
        with self.assertRaises(ValueError): contrast_summary('H3',[pair],resamples=4)


if __name__=='__main__': unittest.main()
