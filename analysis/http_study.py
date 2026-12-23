"""Offline diagnostic replay for the prospective P2-HTTP-1 schedule."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from analysis.cohorts import summarize_cohort
from analysis.http_study_effects import compare
from scripts.artifact_retention import inventory, index_bytes, source_file
from scripts.http_study_schedule import schedule, SCENARIOS
from scripts.validate_contracts import require
from scripts.verify_run import verify_run, bounded_rows, parse_document

NS = 10**9
LIMIT = 2_000_000


def load(path):
    with source_file(path) as stream:
        raw = stream.read(1_048_577)
    require(len(raw) <= 1_048_576, 'oversized descriptor')
    return parse_document(raw.decode('utf-8'))


def fingerprint(root):
    return sha256(index_bytes(inventory(root, max_bytes=1 << 30))).hexdigest()


def metrics(rows, left, right, threshold=100):
    cohort = [r for r in rows if left <= r['send_offset_ns'] < right]
    durations = [r['full_call_duration_ns'] for r in cohort if r['outcome'] == 'success']
    sent = len(cohort)
    errors = sent - len(durations)
    late = sum(t > threshold * 10**6 for t in durations)
    seconds = (right - left) / NS
    return dict(sent=sent, errors=errors, late=late, start_ns=left, end_ns=right,
                goodput=len(durations) / seconds, timely_goodput=(len(durations) - late) / seconds,
                actual_rps=sent / seconds, error_fraction=errors / sent if sent else None,
                violation_fraction=(errors + late) / sent if sent else None)


def event_windows(rows, start, end, lower, upper, width):
    require(0 <= lower <= upper and start + upper + width <= end, 'invalid event bracket')
    midpoint = start + (lower + upper) // 2
    checks = {str(t): metrics(rows, midpoint, midpoint + width, t) for t in (80, 99, 100, 101, 120)}
    for label, offset in [('lower', lower), ('upper', upper)]:
        checks[label] = metrics(rows, start + offset, start + offset + width)
    return checks


def pause_windows(rows, start, end, evidence):
    """Descriptive only. Schedule eligibility and precision are separate."""
    return event_windows(rows, start, end, *evidence['pause'], 5 * NS)


def match_profile(cfg, block, job, timeline):
    scenario = block['scenario']
    if (cfg['algorithm'], cfg['variant']) != (job['algorithm'], job['variant']) or cfg['seeds'] != block['seeds']:
        return 'policy_or_seed_mismatch'
    if scenario == 'C' and job['algorithm'] == 'p2c_peak_ewma':
        if cfg['policy'] != dict(tau_ms=5000, epsilon=.02, beta=0):
            return 'peak_parameters_mismatch'
    elif scenario in ('C', 'D'):
        policy = dict(tau_fast_ms=500, tau_slow_ms=5000, prior_ms=10, min_ms=.001,
                      epsilon=.02, beta=0 if job['variant'] == 'no_age' else .5)
        if cfg['policy'] != policy:
            return 'dae_parameters_mismatch'
    pool, workload = cfg['replicas'], cfg['workload']
    if ((pool['count'], pool['workers'], pool['queue_capacity']) != (4, 4, 64)
            or workload['profile'] != 'delay' or workload['mean_service_ms'] != 10
            or cfg['observations']['slo_ms'] != 100 or cfg['deadlines']['router_ms'] != 2000
            or cfg['deadlines']['client_ms'] != 2500):
        return 'profile_mismatch'
    if scenario in ('G', 'D'):
        rates = cfg['arrivals']
        stages = rates['stages']
        if (rates['start_rate_rps'] != stages[0]['rate_rps']
                or any(s.get('transition') != 'hold' for s in stages)):
            return 'arrival_mismatch'
        if any(s['state'] != dict(available=True, service_multiplier=1, fail_probability=0)
               for s in cfg.get('initial_states', [])):
            return 'unhealthy_initial_state'
    if scenario == 'D':
        if len(stages) != 1 or stages[0]['duration_s'] != 180:
            return 'arrival_mismatch'
        if (cfg['events'] or timeline or workload['distribution'] != 'mixture' or workload['short_ms'] != 6
                or workload['long_ms'] != 86 or workload['long_fraction'] != .05):
            return 'healthy_mixture_required'
        return None
    if scenario == 'C':
        stages = cfg['arrivals']['stages']
        if (timeline or workload['distribution'] != 'deterministic' or len(stages) != 1
                or stages[0]['duration_s'] != 180 or stages[0].get('transition', 'hold') != 'hold'
                or cfg['arrivals'].get('start_rate_rps', stages[0]['rate_rps']) != stages[0]['rate_rps']):
            return 'expected_constant_pause_profile'
        return None
    if workload['distribution'] != 'deterministic' or len(timeline) != 2:
        return 'expected_slow_restore'
    times = (60, 180) if scenario == 'B' else (30, 105)
    for event, time, multiplier in zip(timeline, times, (5, 1)):
        if (event['action'] != 'state' or event['target'] != 'replica-4'
                or event['planned_offset_ns'] != time * NS or event['outcome'] != 'applied'
                or event['state'] != dict(service_multiplier=multiplier, available=True, fail_probability=0)):
            return 'unexpected_control'
    rates = cfg['arrivals']
    phases = [(300, .7)] if scenario == 'B' else [(30, .3), (30, .7), (30, .3), (15, 1.1), (75, .3)]
    if [(s['duration_s'], s['rate_rps']) for s in rates['stages']] != [
            (duration, round(alpha * rates['reference_capacity_rps'])) for duration, alpha in phases]:
        return 'arrival_mismatch'
    return None


def slot_counts(events, selected, workers):
    # One replica boot only. Exclude starts exactly at admission and completed work.
    spans = [(r['start_offset_ns'], r['end_offset_ns']) for r in events
             if r.get('start_offset_ns') is not None and r['end_offset_ns'] > r['start_offset_ns']]
    starts = sorted(s for s, _ in spans)
    ends = sorted(e for _, e in spans)
    counts = Counter()
    for r in events:
        if r.get('request_id') in selected:
            t = r['admit_offset_ns']
            busy = bisect_left(starts, t) - bisect_right(ends, t)
            require(0 <= busy <= workers, 'impossible worker count')
            counts[busy] += 1
    return dict(counts)


def check_multiplier(start, captured, changes):
    expected = 1
    for at, value in changes:
        if start < at or (start == at and captured == expected):
            break
        expected = value
    require(captured == expected, 'service multiplier contradicts replica-local ACK')


def profile_diagnostics(root, cfg, rows, start):
    timeline = [r for r in bounded_rows(root / 'timeline.jsonl') if r['phase'] == 'measurement']
    controls = [{k: e[k] for k in ('target', 'planned_offset_ns', 'actual_lower_offset_ns',
                 'actual_upper_offset_ns', 'reported_replica_offset_ns', 'state')} for e in timeline]
    multipliers = Counter()
    stages = cfg['arrivals']['stages']
    groups, phases = {}, []
    left = start
    for i, stage in enumerate(stages):
        right = left + stage['duration_s'] * NS
        phase = metrics(rows, left, right)
        phase.update(target_rps=stage['rate_rps'], assignments=Counter(), queue_samples=0, queue_total_ns=0)
        phases.append(phase)
        groups.update((r['request_id'], i) for r in rows if left <= r['send_offset_ns'] < right)
        left = right
    busy, n_before, classes = Counter(), Counter(), Counter()
    active = changed = 0
    for r in bounded_rows(root / 'router.stdout', max_events=LIMIT):
        if r['request_id'] in groups and r['replica_id']:
            phases[groups[r['request_id']]]['assignments'][r['replica_id']] += 1
            if r['selected_reason'] == 'policy':
                n_before[r['n_before']] += 1
                active += r['age_active']
                changed += r['age_changes_winner']
    sampled = {}
    for trace in bounded_rows(root / 'policy-traces.jsonl', max_events=LIMIT):
        if trace['request_id'] in groups:
            for candidate in trace['candidates']:
                stats = sampled.setdefault(candidate['n_before'], dict(count=0, max_age_ns=0))
                stats['count'] += 1
                stats['max_age_ns'] = max(stats['max_age_ns'], candidate['oldest_age_ns'])
    for endpoint in cfg['replicas']['endpoints']:
        events = list(bounded_rows(root / (endpoint['id']+'.stdout'), max_events=LIMIT))
        require(len({r['boot_id'] for r in events}) == 1, 'profile requires a single boot')
        changes = [(e['reported_replica_offset_ns'], e['state']['service_multiplier'])
                   for e in controls if e['target'] == endpoint['id']]
        require(all(type(t) is int for t, _ in changes) and changes == sorted(changes),
                'invalid replica-local ACK order')
        busy.update(slot_counts(events, groups, cfg['replicas']['workers']))
        for r in events:
            if r.get('request_id') in groups:
                classes[r['work_class']] += 1
                if r['start_offset_ns'] is not None:
                    check_multiplier(r['start_offset_ns'], r['captured_multiplier'], changes)
                    multipliers[r['captured_multiplier']] += 1
                    phase = phases[groups[r['request_id']]]
                    phase['queue_samples'] += 1
                    phase['queue_total_ns'] += r['queue_duration_ns']
    return dict(phases=phases, controls=controls, captured_multipliers=multipliers,
                busy_workers_at_admission=busy, physical_classes=classes,
                sampled_candidates_by_n=sampled, policy_n_before=n_before,
                age_active=active, age_changes_winner=changed,
                age_counterfactual=cfg['variant'] == 'no_age', capacity_verified=False)


def inspect_run(root, block=None, job=None):
    before = fingerprint(root)
    report = verify_run(root, max_events=LIMIT)
    gates = {k: v['status'] for k, v in report['gates'].items()}
    result = dict(run_id=report['run_id'], inventory_sha256=before, gates=gates,
                  receipt_kind=report['receipt_kind'], receipt_status=report['receipt_status'],
                  arrivals=report['observations'].get('arrival_counts'), cohort=None, primary=None)
    required = ('integrity', 'execution', 'configuration', 'events', 'generator')
    if report['receipt_status'] != 'completed' or any(gates.get(k) != 'pass' for k in required):
        result['status'] = 'invalid_attempt'
    else:
        cfg = load(root / 'resolved-config.json')
        resolution = load(root / 'resolution.json')
        start = resolution['measurement_start_offset_ms'] * 10**6
        end = resolution['measurement_end_offset_ms'] * 10**6
        rows = list(bounded_rows(root / 'client-events.jsonl', max_events=LIMIT))
        count = report['observations']['measurement_client_cohort']['terminal_count']
        result['cohort'] = summarize_cohort(rows, expected_run_id=report['run_id'], start_ns=start,
                                           end_ns=end, sent_count=count, max_events=LIMIT)
        result['measurement'] = metrics(rows, start, end)
        result['status'] = 'unassigned'
        pause = report['observations'].get('service_pause')
        if pause and all(gates.get(k) == 'pass' for k in ('timeline', 'clock_binding', 'physical')):
            result['service_pause'] = pause
            result['sensitivity'] = pause_windows(rows, start, end, pause)
        elif (root / 'service-control.jsonl').exists():
            result['status'] = 'missing_pause_evidence'
        if (block is None and cfg['experiment_id'].startswith('P2-HTTP-1-r2/functional/')
                and all(gates.get(k) == 'pass' for k in ('timeline', 'clock_binding', 'physical'))):
            result.update(profile_diagnostics(root, cfg, rows, start))
        if block is not None:
            timeline = [e for e in bounded_rows(root / 'timeline.jsonl') if e['phase'] == 'measurement']
            reason = match_profile(cfg, block, job, timeline)
            if end - start != block['measurement_seconds'] * NS or start != 90 * NS:
                reason = 'phase_mismatch'
            if block['scenario'] in ('D', 'G'):
                result['capacity_verified'] = False
                if any(gates.get(k) != 'pass' for k in ('timeline', 'clock_binding', 'physical')):
                    reason = 'missing_profile_evidence'
            if block['scenario'] == 'C':
                if not pause or any(gates.get(k) != 'pass' for k in ('timeline', 'clock_binding', 'physical')):
                    reason = 'missing_pause_evidence'
                else:
                    result['capacity_verified'] = False
                    if not pause['within_10ms']:
                        reason = 'pause_interval_too_wide'
            elif pause:
                reason = 'unexpected_service_pause'
            if 'fail' in gates.values():
                reason = 'failed_audit'
            if reason:
                result['status'] = reason
            else:
                result['status'] = 'descriptive'
                result['primary'] = result['measurement']
                if block['scenario'] == 'C':
                    result['primary'] = result['sensitivity']['100']
                    if any(not m['sent'] for m in result['sensitivity'].values()):
                        result['status'] = 'empty_pause_cohort'
                if block['scenario'] == 'B':
                    event = timeline[0]
                    result['sensitivity'] = event_windows(rows, start, end, event['actual_lower_offset_ns'],
                                                         event['actual_upper_offset_ns'], 60 * NS)
                    result['primary'] = result['sensitivity']['100']
                if block['scenario'] in ('G', 'D'):
                    result.update(profile_diagnostics(root, cfg, rows, start))
                result['common_sha256'] = sha256(json.dumps(
                    {k: v for k, v in cfg.items() if k not in ('algorithm', 'variant', 'policy')},
                    sort_keys=True).encode()).hexdigest()
    require(fingerprint(root) == before, 'raw changed during replay')
    return result


def analyze(path):
    plan = schedule()
    digest = sha256((json.dumps(plan, indent=2, sort_keys=True) + '\n').encode()).hexdigest()
    data = load(path)
    require(set(data) == {'schedule_sha256', 'attempts'} and data['schedule_sha256'] == digest,
            'schedule hash mismatch')
    attempts = data['attempts']
    require(isinstance(attempts, list) and len(attempts) <= 500, 'invalid attempt list')
    jobs = {j['id']: (b, j) for stage in plan['stages'].values() for b in stage['blocks'] for j in b['jobs']}
    seen = set()
    groups = {}
    records = []
    for item in attempts:
        require(set(item) == {'job', 'root', 'inventory_sha256'} and item['job'] in jobs, 'unknown job')
        block, job = jobs[item['job']]
        root = (path.parent / item['root']).absolute()
        record = inspect_run(root, block, job)
        require(record['inventory_sha256'] == item['inventory_sha256'], 'inventory hash mismatch')
        require(record['run_id'] not in seen, 'duplicate run')
        seen.add(record['run_id'])
        record['job'] = job['id']
        records.append(record)
        groups.setdefault(block['id'], []).append(record)

    order = list(groups)
    observed = [jobs[r['job']][0]['id'] for r in records]
    require(observed == [key for key in order for _ in groups[key]], 'interleaved blocks')
    expected = [b['id'] for stage in plan['stages'].values() for b in stage['blocks'] if b['id'] in groups]
    require(order == expected, 'block order mismatch')
    coverage = {}
    effects = {}
    for stage, design in plan['stages'].items():
        tables = {s: [] for s in SCENARIOS}
        for block in design['blocks']:
            key = block['id']
            rows = groups.get(key, [])
            if [r['job'] for r in rows] != [j['id'] for j in block['jobs']]:
                coverage[key] = 'missing_or_repeated_or_out_of_order'
            elif any(r['status'] != 'descriptive' for r in rows):
                coverage[key] = 'unusable'
            elif len({r['common_sha256'] for r in rows}) != 1:
                coverage[key] = 'unmatched'
            else:
                coverage[key] = 'complete_descriptive'
                tables[block['scenario']].append({
                    (j['algorithm'], j['variant']): r['primary'] for j, r in zip(block['jobs'], rows)})
        if stage == 'main':
            effects = {s: compare(s, table) for s, table in tables.items()}
    return dict(schedule_sha256=digest, attempts=records, coverage=coverage, main=effects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--run', type=Path)
    source.add_argument('--index', type=Path)
    args = parser.parse_args()
    try:
        report = inspect_run(args.run.absolute()) if args.run else analyze(args.index.absolute())
        report.update(research_results=False, scientific_eligibility=False, frozen=False)
        print(json.dumps(report, allow_nan=False, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        parser.exit(2, f'replay: {error}\n')


if __name__ == '__main__':
    main()
