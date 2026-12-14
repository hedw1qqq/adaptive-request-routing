"""Print the prospective P2-HTTP-1 revision 2 schedule without starting services."""
from hashlib import sha256
import json

RR = ('round_robin', 'default')
LIF = ('p2c_lif', 'default')
DAE = ('p2c_dae', 'default')
NO_AGE = ('p2c_dae', 'no_age')
PEAK = ('p2c_peak_ewma', 'default')

# diagnostic blocks, main blocks, measurement seconds, roles, matched policies
SCENARIOS = {
    'B': (2, 10, 300, ['G1'], (RR, LIF)),
    'C': (2, 10, 180, ['C-age', 'C-Peak'], (DAE, NO_AGE, PEAK)),
    'G': (0, 3, 180, ['joint_load'], (RR, LIF)),
    'D': (1, 3, 180, ['healthy_mixture'], (DAE, NO_AGE)),
}


def digest(label):
    return sha256(('P2-HTTP-1/2/' + label).encode('ascii')).digest()


def orders(group, policies, count):
    """Balance positions by cyclic rotations, alternating orientation for triples."""
    base = sorted(policies, key=lambda p: digest(f'{group}/{p}'))
    rows = []
    for i in range(count):
        cycle, offset = divmod(i, len(base))
        oriented = base if cycle % 2 == 0 else base[::-1]
        rows.append(oriented[offset:] + oriented[:offset])
    return [rows[i] for i in sorted(range(count), key=lambda i: digest(f'{group}/order/{i}'))]


def schedule():
    stages = {}
    seen = {1001, 1002, 1003}
    for stage in ('diagnostic', 'main'):
        blocks = []
        for scenario, (diagnostic, main, seconds, roles, policies) in SCENARIOS.items():
            group = f'{stage}/{scenario}'
            count = diagnostic if stage == 'diagnostic' else main
            for number, order in enumerate(orders(group, policies, count), 1):
                key = f'{group}/{number:02d}'
                seeds = {}
                for stream in ('workload', 'routing', 'fault', 'order'):
                    value = int.from_bytes(digest(f'{key}/{stream}')[:4], 'big') >> 1
                    if not value or value in seen:
                        raise ValueError(f'seed collision at {key}/{stream}')
                    seen.add(value)
                    seeds[stream] = value
                jobs = [dict(id=f'{key}/{algorithm}/{variant}', algorithm=algorithm, variant=variant)
                        for algorithm, variant in order]
                blocks.append(dict(id=key, scenario=scenario, roles=roles, seeds=seeds,
                                   measurement_seconds=seconds, jobs=jobs))
        blocks.sort(key=lambda block: block['seeds']['order'])
        runs = sum(len(block['jobs']) for block in blocks)
        measurement = sum(len(b['jobs']) * b['measurement_seconds'] for b in blocks)
        stages[stage] = dict(blocks=blocks, runs=runs, measurement_seconds=measurement,
                             nominal_seconds=measurement + runs * (90 + 5 + 30))
    return dict(design='P2-HTTP-1', revision=2, frozen=False, research_results=False,
                warmup_seconds=90, drain_seconds=5, cooldown_seconds=30, stages=stages)


if __name__ == '__main__':
    print(json.dumps(schedule(), indent=2, sort_keys=True))
