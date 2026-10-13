"""Functional oracle accepts a correctly reported quality rejection, not valid research data."""
import copy
import unittest
from tests.observed_run_check import check_report


def report():
    observed = ('integrity','execution','configuration','events','generator','timeline','physical','clock_binding')
    unknown = ('source','runtime','precision','measurement_completion')
    return dict(receipt_status='completed',research_results=False,h1_eligible=False,h2_eligible=False,
                gates={**{k:dict(status='pass',reasons=[]) for k in observed},
                       **{k:dict(status='unknown',reasons=['not_verified']) for k in unknown}},
                observations=dict(arrival_counts=dict(planned=390,actual=375,dropped=15,gap=0)))


class ObservedRunCheckTests(unittest.TestCase):
    def test_source_verified_fixture_requires_bound_inventory(self):
        value=report(); value['gates']['source']['status']='pass'
        value['input_inventory_sha256']='a'*64
        value['observations']['source_binding']=dict(kind='owned_run_source_binding',status='pass',scope='app_generator_runner',
                                                    source_verified=True,run_inventory_sha256='a'*64)
        self.assertEqual(check_report(value,expected_source='pass'),'observed_consistent')
        with self.assertRaises(ValueError): check_report(value)
        value['observations']['source_binding']['run_inventory_sha256']='b'*64
        with self.assertRaises(ValueError): check_report(value,expected_source='pass')
    def test_completed_fixture_cannot_hide_invalid_generator_input(self):
        value=report()
        value['gates']['generator_input']=dict(status='fail',reasons=['generator_input_invalid'])
        with self.assertRaises(ValueError): check_report(value)

    def test_rejected_drop_quality_is_retained_as_invalid(self):
        value = report()
        value['gates']['generator'] = dict(status='fail',reasons=['arrival_accounting_or_drops'])
        self.assertEqual(check_report(value),'quality_invalid_generator_drops')
        self.assertEqual(value['gates']['generator']['status'],'fail')

    def test_quality_claim_cannot_hide_unrelated_failures_or_bad_counts(self):
        for change in ('other_failure','wrong_reason','gap','zero_drops','bad_sum','claims_valid'):
            value = report(); value['gates']['generator'] = dict(status='fail',reasons=['arrival_accounting_or_drops'])
            if change=='other_failure': value['gates']['events']['status']='fail'
            elif change=='wrong_reason': value['gates']['generator']['reasons']=['generator_invalid']
            elif change=='gap': value['observations']['arrival_counts']['gap']=5
            elif change=='zero_drops': value['observations']['arrival_counts']['dropped']=0
            elif change=='bad_sum': value['observations']['arrival_counts']['actual']=300
            else: value['research_results']=True
            with self.subTest(change=change),self.assertRaises(ValueError): check_report(value)
