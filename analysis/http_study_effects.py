"""Descriptive P2-HTTP-1 revision 2 block arithmetic."""
import math
import random

from scripts.http_study_schedule import RR, LIF, DAE, NO_AGE, PEAK, SCENARIOS


def intervals(columns):
    """Apply the same whole-block draw to every column."""
    rng = random.Random(91001)
    n = len(next(iter(columns.values())))
    draws = {name: [] for name in columns}
    for _ in range(10000):
        indices = [rng.randrange(n) for _ in range(n)]
        for name, values in columns.items():
            draws[name].append(math.fsum(values[i] for i in indices) / n)
    result = {}
    for name, values in columns.items():
        ordered = sorted(draws[name])
        transform = math.exp if name == 'goodput_ratio' else float
        result[name] = dict(estimate=transform(math.fsum(values) / n),
                            two_sided_95=[transform(ordered[249]), transform(ordered[9749])],
                            lower_95=transform(ordered[499]), upper_95=transform(ordered[9499]))
    return result


def compare(scenario, blocks):
    expected = SCENARIOS[scenario][1]
    policies = SCENARIOS[scenario][4]
    if len(blocks) != expected or any(set(b) != set(policies) for b in blocks):
        return dict(status='incomplete')
    if any(not m['sent'] for b in blocks for m in b.values()):
        return dict(status='empty_cohort')

    def diff(a, b, field='violation_fraction'):
        return [block[a][field] - block[b][field] for block in blocks]

    if scenario in ('G', 'D'):
        values = diff(LIF, RR) if scenario == 'G' else diff(DAE, NO_AGE)
        return dict(status='descriptive', points=values, span=[min(values), max(values)])
    if scenario == 'C':
        columns = {'C-age': diff(DAE, NO_AGE), 'C-Peak': diff(DAE, PEAK)}
        bounds = intervals(columns)
        direction = {k: v['two_sided_95'][1] < 0 for k, v in bounds.items()}
        return dict(status='calculated', points=columns, intervals=bounds,
                    direction=direction, joint=all(direction.values()))
    if any(m['goodput'] <= 0 for b in blocks for m in b.values()):
        return dict(status='undefined_log_goodput')
    columns = dict(G1=diff(LIF, RR), error=diff(LIF, RR, 'error_fraction'),
                   goodput_ratio=[math.log(b[LIF]['goodput'] / b[RR]['goodput']) for b in blocks])
    bounds = intervals(columns)
    criterion = (bounds['G1']['upper_95'] < 0 and bounds['G1']['estimate'] <= -.005
                 and bounds['error']['upper_95'] <= .005 and bounds['goodput_ratio']['lower_95'] >= .98)
    points = dict(columns, goodput_ratio=[b[LIF]['goodput'] / b[RR]['goodput'] for b in blocks])
    return dict(status='calculated', points=points, intervals=bounds, arithmetic_criterion=criterion)
