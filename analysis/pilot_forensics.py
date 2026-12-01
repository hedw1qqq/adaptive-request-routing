"""Read-only client/router postmortem for exploratory pilot runs.

Client offsets define the cohort; router offsets are deliberately not compared
with client offsets. Output is descriptive, not a matched causal estimate.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

MAX_LINE = 1 << 20
DEFAULT_RECORDS = 300_000
DEFAULT_BYTES = 1 << 30


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, 'duplicate JSON key')
        value[key] = item
    return value


def _json(raw):
    return json.loads(raw, object_pairs_hook=_unique_pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))


def _rows(path, expected_hash, max_records, max_bytes):
    require(path.is_file() and not path.is_symlink(), 'missing/nonregular raw stream')
    sha = hashlib.sha256()
    total = 0
    with path.open('rb') as f:
        for n, line in enumerate(f, 1):
            require(n <= max_records and len(line) <= MAX_LINE and line.endswith(b'\n'), 'JSONL record bound/framing')
            total += len(line)
            require(total <= max_bytes, 'raw byte budget')
            sha.update(line)
            value = _json(line.decode('utf-8'))
            require(isinstance(value, dict), 'JSONL row is not an object')
            yield value
    require(sha.hexdigest() == expected_hash, 'raw stream SHA256 differs from execution receipt')


def _nearest_ns(values, percentile):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percentile) - 1)]


def _summarize(rows, slo_ns):
    values = [v['full_call_duration_ns'] for v in rows if v['outcome'] == 'success']
    result = dict(requests=len(rows), successes=len(values), errors=len(rows) - len(values),
                  slo_violations=sum(v['outcome'] != 'success' or v['full_call_duration_ns'] > slo_ns for v in rows))
    for name, p in [('p50', .5), ('p95', .95), ('p99', .99)]:
        result[name + '_success_full_call_ms'] = (None if not values else _nearest_ns(values, p) / 1e6)
    return result


def summarize_pilot(clients, routers, *, run_id, algorithm, variant, start_ns, end_ns, slo_ns):
    """Join by request ID only. Callers must separately verify complete raw."""
    require(0 <= start_ns < end_ns and slo_ns > 0 and run_id, 'invalid pilot cohort')
    cohort = {}
    for c in clients:
        require(c.get('run_id') == run_id and isinstance(c.get('request_id'), str), 'foreign client identity')
        send, finish, duration = (c.get(k) for k in ('send_offset_ns', 'terminal_offset_ns', 'full_call_duration_ns'))
        require(all(type(x) is int and x >= 0 for x in (send, finish, duration)) and
                finish >= send and duration == finish - send, 'invalid client timing')
        if start_ns <= send < end_ns:
            require(c['request_id'] not in cohort, 'duplicate client cohort identity')
            require(c.get('outcome') in ('success', 'upstream_failure', 'queue_full', 'transport_error',
                    'deadline', 'client_cancel', 'invalid_response', 'not_sent', 'router_overload',
                    'no_healthy', 'invalid_request', 'request_too_large'), 'unknown client outcome')
            cohort[c['request_id']] = c
    routed = {}
    seen = set()
    for r in routers:
        require(r.get('run_id') == run_id and isinstance(r.get('request_id'), str), 'foreign router identity')
        key = r['request_id']
        require(key not in seen, 'duplicate router terminal')
        seen.add(key)
        if key in cohort:
            require(r.get('selected_reason') in ('policy', 'explore', 'reject') and
                    type(r.get('age_active')) is bool and type(r.get('age_changes_winner')) is bool,
                    'invalid selected reason/age flags')
            require(not r['age_changes_winner'] or r['age_active'], 'age changed without active term')
            if cohort[key]['outcome'] == 'success':
                require(r.get('outcome') == 'success' and r.get('replica_id') == cohort[key]['replica_id'],
                        'successful client/router contradiction')
            routed[key] = r
    selection = {'policy': 0, 'explore': 0, 'reject': 0, 'no_router': 0}
    by_replica, by_age = {}, {'active': [], 'inactive': [], 'changed': [], 'unchanged': []}
    by_replica_policy = {}
    for key, c in cohort.items():
        r = routed.get(key)
        if r is None:
            selection['no_router'] += 1
            continue
        selection[r['selected_reason']] += 1
        rep = r.get('replica_id') or 'unselected'
        by_replica.setdefault(rep, []).append(c)
        counters = by_replica_policy.setdefault(rep, dict(policy=0, explore=0, reject=0,
                                                       age_active=0, age_changes_winner=0))
        counters[r['selected_reason']] += 1
        if algorithm == 'p2c_dae' and r['selected_reason'] == 'policy':
            counters['age_active'] += int(r['age_active'])
            counters['age_changes_winner'] += int(r['age_changes_winner'])
        # A counterfactual trace says only how this single choice might differ,
        # not what an alternate policy's future queue/latency trajectory would be.
        if algorithm == 'p2c_dae' and r['selected_reason'] == 'policy':
            by_age['active' if r['age_active'] else 'inactive'].append(c)
            by_age['changed' if r['age_changes_winner'] else 'unchanged'].append(c)
    age_kind = ('actual_age_influence_vs_no_age_single_decision' if variant != 'no_age'
                else 'hypothetical_age_if_enabled_single_decision') if algorithm == 'p2c_dae' else 'not_applicable'
    return dict(kind='exploratory_pilot_forensics', research_results=False,
                causal_effect_estimated=False, precision_verified=False,
                run_id=run_id, algorithm=algorithm, variant=variant,
                cohort_client_ns=dict(start=start_ns, end=end_ns), slo_ms=slo_ns / 1e6,
                selection=selection, totals=_summarize(list(cohort.values()), slo_ns),
                by_selected_replica={k: _summarize(v, slo_ns) | dict(policy_counters=by_replica_policy[k])
                                     for k, v in sorted(by_replica.items())},
                age_flag_meaning=age_kind,
                by_age_flag={k: _summarize(v, slo_ns) for k, v in by_age.items()} if algorithm == 'p2c_dae' else None,
                interpretation='descriptive_association_only_no_alternative_policy_trajectory')


def inspect_run(root, *, start_s, end_s, slo_ms, max_records=DEFAULT_RECORDS, max_bytes=DEFAULT_BYTES):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'invalid run directory')
    receipt = _json((root / 'execution-receipt.json').read_text('utf-8'))
    hashes = receipt.get('artifact_sha256')
    require(isinstance(hashes, dict) and all(isinstance(hashes.get(p), str) and len(hashes[p]) == 64
            for p in ('client-events.jsonl', 'router.stdout', 'resolved-config.json')), 'missing raw/config hashes')
    config_path = root / 'resolved-config.json'
    require(config_path.is_file() and not config_path.is_symlink(), 'missing/nonregular config')
    config_raw = config_path.read_bytes()
    require(len(config_raw) <= MAX_LINE and hashlib.sha256(config_raw).hexdigest() == hashes['resolved-config.json'],
            'resolved config SHA256 differs from execution receipt')
    config = _json(config_raw.decode('utf-8'))
    require(receipt.get('status') == 'completed' and receipt.get('run_id') and
            config.get('algorithm') in ('p2c_dae', 'p2c_peak_ewma'), 'unsupported/uncompleted pilot')
    require(all(type(x) in (int, float) and math.isfinite(x) for x in (start_s, end_s, slo_ms)) and
            0 <= start_s < end_s and slo_ms > 0 and
            type(max_records) is int and 1 <= max_records <= 1_000_000 and
            type(max_bytes) is int and 1 <= max_bytes <= (2 << 30), 'invalid bounds')
    return summarize_pilot(_rows(root / 'client-events.jsonl', hashes['client-events.jsonl'], max_records, max_bytes),
                           _rows(root / 'router.stdout', hashes['router.stdout'], max_records, max_bytes),
                           run_id=receipt['run_id'], algorithm=config['algorithm'], variant=config['variant'],
                           start_ns=round(start_s * 1e9), end_ns=round(end_s * 1e9), slo_ns=round(slo_ms * 1e6))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True, help='immutable verified run directory')
    parser.add_argument('--start-s', type=float, required=True, help='client send offset from producer origin')
    parser.add_argument('--end-s', type=float, required=True, help='exclusive client send offset')
    parser.add_argument('--slo-ms', type=float, default=100)
    parser.add_argument('--max-records', type=int, default=DEFAULT_RECORDS)
    parser.add_argument('--max-bytes', type=int, default=DEFAULT_BYTES)
    args = parser.parse_args()
    print(json.dumps(inspect_run(args.input, start_s=args.start_s, end_s=args.end_s,
                                slo_ms=args.slo_ms, max_records=args.max_records,
                                max_bytes=args.max_bytes), sort_keys=True, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError) as error:
        parser_message = str(error) or type(error).__name__
        raise SystemExit(f'pilot-forensics: {parser_message}')
