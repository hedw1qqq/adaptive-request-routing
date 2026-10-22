"""Known-data aggregation/metadata contracts; IO chain has a separate Go/raw checker."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from analysis.batches import _expected,_pair_metadata,_summarize,analyze_batches,ROLES,VARIANTS
from analysis.contrasts import paired_effects
from tests.test_analysis_contrasts import configurations,cohort
from tests.test_batch_verification import fixture,read,doc,resign_batch,encoded


def metadata():
    configs=configurations('H1');result=[]
    for i,config in enumerate(configs):
        seeds=dict(workload=2006,routing=102006,fault=202006,order=302006)
        config['seeds']=seeds;config['observations']['seed']=402006
        job=dict(series='S1',cell_key='delay/E05a',profile='delay',scenario='E05a',block=2006,seeds=deepcopy(seeds),
            order_stratum='synthetic_matched_group',measurement_seconds=300,algorithm=config['algorithm'],variant=config['variant'])
        result.append(dict(config=config,job=job,plan=dict(warmup_seconds=90),template_config_sha256='a'*64,
            load_plan=dict(run_id=str(i),endpoint='http://router:8080/v1/work'),
            measurement_start_offset_ms=90000,measurement_end_offset_ms=390000))
    return result


def plan_fixture():
    return dict(primary_blocks=10,jobs=[dict(series='S1',cell_key='delay/'+scenario,profile='delay',scenario=scenario,
        block=block,measurement_seconds=300,algorithm=algorithm,variant=variant)
        for scenario in ('E01','E05a') for block in range(2001,2011) for algorithm,variant in ROLES])


def paired_blocks(hypothesis='H1'):
    cell='delay/E01' if hypothesis=='H2' else 'delay/E05a';width=300000000000 if hypothesis=='H2' else 60000000000 if hypothesis=='H3' else 5000000000
    variants=('nominal',) if hypothesis=='H2' else VARIANTS
    result={}
    for block in range(2001,2011):
        pairs={}
        for name in variants:
            treatment=cohort('t'+str(block),n=10,width=width)
            comparator=cohort('c'+str(block),n=10,late=1,width=width)
            if name.endswith('_quantization'):
                treatment.update(sensitivity_role='treatment',sensitivity_ns=1000000)
                comparator.update(sensitivity_role='comparator',sensitivity_ns=1000000)
            pairs[name]=paired_effects(block,treatment,comparator)
        result[cell,block]=dict(status='observed_descriptive',pairs={hypothesis:dict(metadata={},variants=pairs,null_reason=None)})
    return dict(cell_key=cell,block_ids=list(range(2001,2011)),nominal_n=10),result


class BatchAnalysisTests(unittest.TestCase):
    def test_expected_primary_counts_come_from_complete_nominal_plan(self):
        plan=plan_fixture();result=_expected(plan)
        self.assertEqual(result['H1']['block_ids'],list(range(2001,2011)))
        self.assertEqual(result['H2']['nominal_n'],10)
        for mutation in ('missing','duplicate_role','wrong_cell'):
            value=deepcopy(plan)
            if mutation=='missing': value['jobs'].pop()
            elif mutation=='duplicate_role': value['jobs'][0]['algorithm']='p2c_lif'
            else: value['jobs'][0]['cell_key']='delay/E05a'
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): _expected(value)

    def test_metadata_common_load_seeds_labels_and_phase_must_match(self):
        treatment,control=metadata();before=deepcopy((treatment,control))
        self.assertTrue(_pair_metadata('H1',treatment,control)['metadata_agreement'])
        self.assertEqual((treatment,control),before)
        for mutation in ('template','load','label','phase','block_seed'):
            treatment,control=metadata()
            if mutation=='template': control['template_config_sha256']='b'*64
            elif mutation=='load': control['load_plan']['endpoint']='http://other/v1/work'
            elif mutation=='label': control['job']['variant']='default'
            elif mutation=='phase': control['measurement_start_offset_ms']+=1
            else:
                for value in (treatment,control):
                    value['job']['seeds']['workload']+=1;value['config']['seeds']['workload']+=1
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): _pair_metadata('H1',treatment,control)

    def test_no_subset_bootstrap_for_missing_or_invalid_block(self):
        spec,blocks=paired_blocks();blocks.pop(('delay/E05a',2010))
        result=_summarize('H1',spec,blocks,resamples=40,seed=91001)
        self.assertEqual(result['available_n'],9);self.assertIsNone(result['variants'])
        self.assertEqual(result['missing_blocks'],[dict(block_id=2010,reason='block_not_selected')])
        spec,blocks=paired_blocks();blocks['delay/E05a',2002]=dict(status='quality_invalid',pairs={})
        result=_summarize('H1',spec,blocks,resamples=40,seed=91001)
        self.assertEqual(result['available_n'],9);self.assertIsNone(result['variants'])
        self.assertEqual(result['missing_blocks'][0]['reason'],'quality_invalid')

    def test_all_variants_use_same_full_blocks_and_boundary_change_is_explicit(self):
        spec,blocks=paired_blocks();result=_summarize('H1',spec,blocks,resamples=40,seed=91001)
        self.assertTrue(result['required_numeric_rule_satisfied']);self.assertFalse(result['boundary_sensitive'])
        self.assertTrue(result['all_boundary_numeric_rules_satisfied']);self.assertIsNone(result['scientific_conclusion'])
        self.assertEqual({v['bootstrap']['n_blocks'] for v in result['variants'].values()},{10})
        for entry in blocks.values():
            entry['pairs']['H1']['variants']['conditional_right']['block']['effects']['violation_difference']['value']=.1
        changed=_summarize('H1',spec,blocks,resamples=40,seed=91001)
        self.assertTrue(changed['required_numeric_rule_satisfied']);self.assertTrue(changed['boundary_sensitive'])
        self.assertFalse(changed['all_boundary_numeric_rules_satisfied'])

    def test_structural_failure_and_unknown_native_bound_do_not_pass(self):
        spec,blocks=paired_blocks();result=_summarize('H1',spec,blocks,resamples=40,seed=91001,structural_failure=True)
        self.assertEqual(result['available_n'],10);self.assertIsNone(result['variants'])
        self.assertEqual(result['summary_null_reason'],'batch_structure_invalid')
        spec,blocks=paired_blocks('H2');result=_summarize('H2',spec,blocks,resamples=40,seed=91001)
        self.assertEqual(result['available_n'],10);self.assertIsNone(result['required_numeric_rule_satisfied'])
        self.assertIsNone(result['variants']['nominal']['criteria']['conservative_native']['satisfied'])

    def test_input_descriptors_bounds_and_overlap_rejected_before_io(self):
        for inputs,options in [([],{}),([dict(root='unused',report={})],{}),([dict(root='unused')],dict(max_events_per_batch=True)),
            ([dict(root='unused')],dict(max_total_bytes=0)),([dict(root='unused')],dict(resamples=0))]:
            with self.subTest(inputs=inputs,options=options),self.assertRaises(ValueError): analyze_batches(inputs,**options)
        with tempfile.TemporaryDirectory() as tmp:
            for child in (Path(tmp),Path(tmp)/'child'):
                with self.subTest(child=child),self.assertRaises(ValueError): analyze_batches([dict(root=tmp),dict(root=child)])

    def test_global_run_ids_cannot_be_reused_under_another_batch_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            first=Path(tmp)/'first';second=Path(tmp)/'second';fixture(first,counts=(1,));fixture(second,counts=(1,))
            ledger=[json.loads(line) for line in (second/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
            for row in ledger: row['batch_id']='another_synthetic_batch'
            (second/'batch-ledger.jsonl').write_bytes(b''.join(encoded(row) for row in ledger))
            receipt=read(second,'execution-receipt.json');receipt['batch_id']='another_synthetic_batch'
            doc(second,'execution-receipt.json',receipt);resign_batch(second)
            with self.assertRaisesRegex(ValueError,'duplicate run identity across batches'):
                analyze_batches([dict(root=first),dict(root=second)])


if __name__=='__main__': unittest.main()
