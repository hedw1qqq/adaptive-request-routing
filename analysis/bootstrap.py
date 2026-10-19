"""Whole supplied-block resampling. Pair provenance and scientific eligibility are external."""
import math
import random
import re

from scripts.validate_contracts import require


def _mean(values):
    n=len(values)
    try: return math.fsum(values)/n
    except OverflowError:
        # Finite inputs have a finite convex mean, even near float's limit.
        scale=max(abs(value) for value in values)
        return math.fsum(value/scale for value in values)/n*scale


def _percentile(ordered,numerator,denominator):
    return ordered[(len(ordered)*numerator+denominator-1)//denominator-1]


def block_bootstrap(blocks,*,resamples=10000,seed=91001):
    """Arithmetic means/percentile bounds over complete supplied block effects.

    A missing effect invalidates that endpoint across the whole input sample;
    it never removes a block. One shared index vector is drawn per resample.
    """
    require(type(resamples) is int and 1<=resamples<=10000,'invalid resample budget')
    require(type(seed) is int and 0<=seed<=2**64-1,'invalid bootstrap seed')
    rows=[];identifiers=set();names=None
    for row in blocks:
        require(len(rows)<64 and isinstance(row,dict) and set(row)=={'block_id','effects'},'invalid/bounded paired block')
        identifier=row['block_id'];effects=row['effects']
        require(type(identifier) is int and 1<=identifier<=2**64-1 and identifier not in identifiers,'invalid/duplicate block ID')
        require(isinstance(effects,dict) and 1<=len(effects)<=8 and
                all(isinstance(k,str) and re.fullmatch('[a-z][a-z0-9_]{0,63}',k) for k in effects),'invalid effect endpoints')
        require(names is None or set(effects)==set(names),'block endpoint keys differ')
        names=sorted(effects)
        copied={}
        for name in names:
            entry=effects[name]
            require(isinstance(entry,dict) and set(entry)=={'value','reason'},'invalid block effect')
            value,reason=entry['value'],entry['reason']
            if value is None:
                require(isinstance(reason,str) and 1<=len(reason)<=256,'missing effect needs reason')
            else:
                require(type(value) in (int,float) and reason is None,'invalid effect number/reason')
                try: value=float(value)
                except OverflowError as error: raise ValueError('unrepresentable effect') from error
                require(math.isfinite(value),'nonfinite block effect')
            copied[name]=dict(value=value,reason=reason)
        identifiers.add(identifier);rows.append(dict(block_id=identifier,effects=copied))
    rows.sort(key=lambda row:row['block_id']);names=names or []
    n=len(rows);metrics={};complete={}
    for name in names:
        missing=[row['block_id'] for row in rows if row['effects'][name]['value'] is None]
        metrics[name]=dict(n_blocks=n,n_present=n-len(missing),missing_block_ids=missing,
            point_estimate=None,ci95=None,family_bounds=None,null_reason='incomplete_blocks' if missing else None)
        if not missing:
            complete[name]=[row['effects'][name]['value'] for row in rows]
            metrics[name]['point_estimate']=_mean(complete[name])
    sampled={name:[] for name in complete}
    generated=resamples if complete else 0
    rng=random.Random(seed)
    for _ in range(generated):
        indices=[rng.randrange(n) for _ in range(n)]
        for name,values in complete.items(): sampled[name].append(_mean([values[i] for i in indices]))
    for name,values in sampled.items():
        ordered=sorted(values)
        metrics[name]['ci95']=dict(lower=_percentile(ordered,1,40),upper=_percentile(ordered,39,40))
        metrics[name]['family_bounds']=dict(lower=_percentile(ordered,1,60),upper=_percentile(ordered,59,60))
    return dict(schema_version=1,protocol_version=2,kind='paired_block_bootstrap_calculation',scope='calculation_only',
        research_results=False,pair_identity_verified=False,independent_unit='supplied_paired_block',
        n_blocks=n,block_ids=[row['block_id'] for row in rows],blocks=rows,metrics=metrics,
        resamples=resamples,resamples_generated=generated,seed=seed,
        percentile_method='empirical_inverse_cdf_nearest_rank',
        null_reason='empty_blocks' if not rows else 'all_endpoints_incomplete' if not complete else None)
