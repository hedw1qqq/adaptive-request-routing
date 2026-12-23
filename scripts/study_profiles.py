"""Resolve W1 job parameters for G/D into an existing v1 bench configuration."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from scripts.http_study_schedule import digest, schedule
from scripts.validate_contracts import load_document, require, validate_document


def profile(base, job_id, reference, vus, *, c3=None, functional=False):
    validate_document('config', base)
    require(type(reference) is int and reference >= 2 and type(vus) is int and vus > 0,
            'positive VU count and integer reference >= 2 required')
    jobs = {j['id']: (b, j) for stage in schedule()['stages'].values() for b in stage['blocks']
            if b['scenario'] in ('G', 'D') for j in b['jobs']}
    require(job_id in jobs, 'unknown G/D job')
    block, job = jobs[job_id]
    scenario = block['scenario']
    cfg = deepcopy(base)
    pool = cfg['replicas']
    require([e['id'] for e in pool['endpoints']] == [f'replica-{i}' for i in range(1, 5)]
            and pool['workers'] == 4 and pool['queue_capacity'] == 64
            and cfg['observations']['slo_ms'] == 100 and cfg['deadlines']['router_ms'] == 2000
            and cfg['deadlines']['client_ms'] == 2500, 'incompatible bench profile')
    key = block['id']
    seeds = block['seeds']
    if functional:
        key = 'functional/' + key
        seeds = {s: int.from_bytes(digest(key+'/'+s)[:4], 'big') >> 1 for s in seeds}
    cfg.update(experiment_id='P2-HTTP-1-r2/'+key, seeds=seeds, algorithm=job['algorithm'],
               variant=job['variant'], events=[], policy={})
    cfg['initial_states'] = [dict(replica_id=e['id'], state=dict(service_multiplier=1, available=True,
                             fail_probability=0)) for e in pool['endpoints']]
    work = cfg['workload']
    work.update(profile='delay', mean_service_ms=10, cpu_iterations=0)
    # Legacy scenario labels select the closest v1 family. Only W1 identifies the study.
    if scenario == 'D':
        cfg['scenario'] = 'E11b'
        work.update(distribution='mixture', short_ms=6, long_ms=86, long_fraction=.05)
        cfg['policy'] = dict(tau_fast_ms=500, tau_slow_ms=5000, prior_ms=10, min_ms=.001,
                             epsilon=.02, beta=0 if job['variant'] == 'no_age' else .5)
        require(type(c3) is int and c3 >= 2, 'D requires independent C3')
        limit = 4*c3//5
        rate = max((r for r in (800, 900, 1000) if r <= limit), default=limit)
        phases = [(180, rate)]
    else:
        require(c3 is None, 'G uses only C4')
        cfg['scenario'] = 'E03'
        work.update(distribution='deterministic', short_ms=10, long_ms=10, long_fraction=0)
        phases = [(s, round(a*reference)) for s, a in ((30,.3),(30,.7),(30,.3),(15,1.1),(75,.3))]
        for t, multiplier in ((30, 5), (105, 1)):
            cfg['events'].append(dict(type='state', event_id=f'g-{t}', offset_s=t, replica_ids=['replica-4'],
                                      state=dict(service_multiplier=multiplier, available=True, fail_probability=0)))
    cfg['arrivals'] = dict(reference_capacity_rps=reference, start_rate_rps=phases[0][1],
                           preallocated_vus=vus, max_vus=vus,
                           stages=[dict(duration_s=s, rate_rps=r, transition='hold') for s, r in phases])
    validate_document('config', cfg)
    return cfg


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, type=Path)
    parser.add_argument('--job', required=True)
    parser.add_argument('--c4', type=int, required=True)
    parser.add_argument('--c3', type=int, help='required for D')
    parser.add_argument('--vus', type=int, required=True)
    parser.add_argument('--functional', action='store_true', help='use independent functional seeds')
    args = parser.parse_args()
    base = load_document(args.base.read_text('utf-8'), args.base.suffix)
    print(json.dumps(profile(base, args.job, args.c4, args.vus, c3=args.c3, functional=args.functional),
                     indent=2, sort_keys=True, allow_nan=False))
