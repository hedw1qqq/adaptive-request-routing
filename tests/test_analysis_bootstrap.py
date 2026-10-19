"""Supplied paired block bootstrap arithmetic, not scientific study evidence."""
from copy import deepcopy
import math
import unittest
from unittest.mock import patch

from analysis.bootstrap import block_bootstrap


def block(identifier,**values):
    return dict(block_id=identifier,effects={name:dict(value=value,reason='synthetic_missing' if value is None else None)
                                            for name,value in values.items()})


class BlockBootstrapTests(unittest.TestCase):
    def test_enumerable_two_block_resampling_uses_shared_index_vectors(self):
        # Four possible n=2 draws: 00,01,10,11; x means0,1,1,2 and y0,2,2,4.
        rows=[block(1,x=0,y=0),block(2,x=2,y=4)]
        with patch('analysis.bootstrap.random.Random') as factory:
            rng=factory.return_value;rng.randrange.side_effect=[0,0,0,1,1,0,1,1]
            result=block_bootstrap(rows,resamples=4)
        self.assertEqual(rng.randrange.call_count,8)
        self.assertEqual(result['metrics']['x']['point_estimate'],1)
        self.assertEqual(result['metrics']['y']['point_estimate'],2)
        self.assertEqual(result['metrics']['x']['ci95'],dict(lower=0,upper=2))
        self.assertEqual(result['metrics']['y']['family_bounds'],dict(lower=0,upper=4))

    def test_constant_blocks_have_degenerate_intervals_without_new_observations(self):
        result=block_bootstrap([block(1,effect=-.01),block(2,effect=-.01)])
        self.assertEqual(result['n_blocks'],2)
        self.assertEqual(result['resamples_generated'],10000)
        self.assertEqual(result['seed'],91001)
        self.assertEqual(result['metrics']['effect']['ci95'],dict(lower=-.01,upper=-.01))
        self.assertFalse(result['research_results']);self.assertFalse(result['pair_identity_verified'])

    def test_rational_percentiles_use_inverse_cdf_without_linear_interpolation(self):
        draws=[0,0]+[0,1]*38+[1,1]
        with patch('analysis.bootstrap.random.Random') as factory:
            factory.return_value.randrange.side_effect=draws
            result=block_bootstrap([block(1,effect=0),block(2,effect=40)],resamples=40)
        self.assertEqual(result['metrics']['effect']['ci95'],dict(lower=0,upper=20))
        self.assertEqual(result['metrics']['effect']['family_bounds'],dict(lower=0,upper=40))

    def test_permutation_determinism_and_no_caller_mutation(self):
        rows=[block(20,effect=.01,guard=.03),block(10,effect=-.02,guard=.04),block(30,effect=.03,guard=.01)]
        before=deepcopy(rows)
        result=block_bootstrap(iter(rows),resamples=200)
        self.assertEqual(result,block_bootstrap(iter(reversed(rows)),resamples=200))
        self.assertEqual(rows,before)
        self.assertEqual(result['block_ids'],[10,20,30])

    def test_missing_effect_does_not_drop_the_block_or_report_subset_mean(self):
        result=block_bootstrap([block(1,effect=-.1,guard=0),block(2,effect=None,guard=.2)],resamples=20)
        missing=result['metrics']['effect']
        self.assertEqual(result['n_blocks'],2)
        self.assertIsNone(missing['point_estimate']);self.assertIsNone(missing['family_bounds'])
        self.assertEqual(missing['missing_block_ids'],[2])
        self.assertEqual(missing['null_reason'],'incomplete_blocks')
        self.assertEqual(result['metrics']['guard']['point_estimate'],.1)
        self.assertEqual(len(result['blocks']),2)

    def test_empty_and_all_missing_do_not_invent_resamples(self):
        result=block_bootstrap([])
        self.assertEqual(result['metrics'],{});self.assertEqual(result['null_reason'],'empty_blocks')
        self.assertEqual(result['resamples_generated'],0)
        missing=block_bootstrap([block(1,effect=None)])
        self.assertEqual(missing['resamples_generated'],0)
        self.assertIsNone(missing['metrics']['effect']['point_estimate'])

    def test_finite_extreme_mean_does_not_overflow(self):
        for value in (1e308,float.fromhex('0x1.fffffffffffffp+1023')):
            result=block_bootstrap([block(i+1,effect=value) for i in range(3)],resamples=4)
            self.assertTrue(math.isfinite(result['metrics']['effect']['point_estimate']))
            self.assertAlmostEqual(result['metrics']['effect']['point_estimate']/value,1)

    def test_smallest_finite_effect_is_not_lost_by_dividing_before_summing(self):
        tiny=float.fromhex('0x0.0000000000001p-1022')
        result=block_bootstrap([block(i+1,effect=tiny) for i in range(3)],resamples=4)
        self.assertEqual(result['metrics']['effect']['point_estimate'],tiny)
        self.assertEqual(result['metrics']['effect']['ci95'],dict(lower=tiny,upper=tiny))

    def test_invalid_types_missing_reasons_duplicate_and_bounds_rejected(self):
        for mutation in ('duplicate','keys','reason','value_reason','bool','nan','inf','empty_endpoint','too_many_blocks','extra'):
            rows=[block(1,effect=.01),block(2,effect=.02)]
            if mutation=='duplicate': rows[1]['block_id']=1
            elif mutation=='keys': rows[1]['effects']={'other':dict(value=0,reason=None)}
            elif mutation=='reason': rows[1]['effects']['effect']=dict(value=None,reason=None)
            elif mutation=='value_reason': rows[1]['effects']['effect']['reason']='contradiction'
            elif mutation=='bool': rows[1]['effects']['effect']['value']=True
            elif mutation=='nan': rows[1]['effects']['effect']['value']=float('nan')
            elif mutation=='inf': rows[1]['effects']['effect']['value']=float('inf')
            elif mutation=='empty_endpoint': rows[1]['effects']={}
            elif mutation=='too_many_blocks': rows=[block(i+1,effect=0) for i in range(65)]
            else: rows[1]['unrecognized']=True
            with self.subTest(mutation=mutation),self.assertRaises(ValueError): block_bootstrap(rows,resamples=2)
        for options in (dict(resamples=0),dict(resamples=10001),dict(resamples=True),dict(seed=-1),dict(seed=True)):
            with self.subTest(options=options),self.assertRaises(ValueError): block_bootstrap([block(1,effect=0)],**options)


if __name__=='__main__': unittest.main()
