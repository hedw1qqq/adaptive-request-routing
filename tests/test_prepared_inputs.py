"""Synthetic capture metadata contracts, not canonical compiler/pilot evidence."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from scripts.prepared_inputs import inspect_prepared_inputs,check_common_template


def fixture(registered=False,pilot=False):
    template=json.loads((Path(__file__).parent/'fixtures/contracts/config-valid.json').read_text('utf-8'))
    template['arrivals']['reference_capacity_rps']=1000.25
    template_raw=json.dumps(template,indent=2)+'\n'
    plan=dict(kind='protocol2_registered_plan' if registered else 'protocol2_budget_plan',preliminary=not registered,
        primary_blocks=10,warmup_seconds=90,drain_seconds=5,cooldown_seconds=30,schedule_order_seed=300000,
        order_algorithm='stratified-cyclic-PCG-FNV1a-v1',registration_sha256='',e09_rates=[.8,1,1.2],e09_source=None)
    registration=None
    if registered:
        selection_raw=None
        if pilot:
            selection_raw=json.dumps(dict(schema_version=1,protocol_version=2,kind='e09_pilot_selection',pilot_block_ids=[1001,1002,1003],
                e09_rates=[.65,.85,1.05],inputs=[dict(path='synthetic.jsonl',sha256='b'*64)]),indent=2)+'\n'
            plan.update(e09_rates=[.65,.85,1.05],e09_source=dict(path='selection.json',sha256=hashlib.sha256(selection_raw.encode()).hexdigest()))
        registration_raw=json.dumps(dict(schema_version=1,protocol_version=2,kind='protocol2_plan_registration',
            **{k:v for k,v in plan.items() if k in ('primary_blocks','warmup_seconds','drain_seconds','cooldown_seconds','schedule_order_seed','e09_rates','e09_source')}),indent=2)+'\n'
        plan['registration_sha256']=hashlib.sha256(registration_raw.encode()).hexdigest()
        registration=dict(registration_json=registration_raw,pilot_selection_json=selection_raw)
    document=dict(schema_version=1,protocol_version=2,kind='protocol2_prepared_inputs',research_results=False,
        plan_json=json.dumps(plan),templates={'delay':template_raw},registration=registration)
    schedule=dict(plan=deepcopy(plan),template_sha256={'delay':hashlib.sha256(template_raw.encode()).hexdigest()})
    return document,schedule


class PreparedInputTests(unittest.TestCase):
    def test_exact_fractional_template_bytes_and_registration_status(self):
        for registered,pilot,status in [(False,False,'unknown'),(True,False,'pass'),(True,True,'unknown')]:
            document,schedule=fixture(registered,pilot)
            raw,templates,registration=inspect_prepared_inputs(document,schedule)
            self.assertEqual(raw,document['plan_json'].encode('utf-8'))
            self.assertEqual(templates['delay']['arrivals']['reference_capacity_rps'],1000.25)
            self.assertEqual(registration['status'],status)

    def test_hash_parameter_profile_and_registration_corruption(self):
        for mutation in ('template_whitespace','profile','plan','registration','selection','oversize'):
            with self.subTest(mutation=mutation):
                document,schedule=fixture(True,True)
                if mutation=='template_whitespace': document['templates']['delay']+=' '
                elif mutation=='profile':
                    data=json.loads(document['templates']['delay']);data['workload']['profile']='cpu'
                    document['templates']['delay']=json.dumps(data)
                    schedule['template_sha256']['delay']=hashlib.sha256(document['templates']['delay'].encode()).hexdigest()
                elif mutation=='plan':
                    data=json.loads(document['plan_json']);data['warmup_seconds']=180;document['plan_json']=json.dumps(data)
                elif mutation=='registration': document['registration']['registration_json']+=' '
                elif mutation=='selection': document['registration']['pilot_selection_json']+=' '
                else: document['registration']['registration_json']=' '*65537
                with self.assertRaises(ValueError): inspect_prepared_inputs(document,schedule)

    def test_common_control_parameters_cannot_drift(self):
        document,schedule=fixture();_,templates,_=inspect_prepared_inputs(document,schedule)
        config=deepcopy(templates['delay']);check_common_template(config,templates['delay'])
        config['resources']['router']['memory_mb']+=1
        with self.assertRaises(ValueError): check_common_template(config,templates['delay'])


if __name__=='__main__': unittest.main()
