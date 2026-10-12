"""Independent compiled-service configuration/raw audit, not research data."""
import argparse
import hashlib
from pathlib import Path

from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import load_document, validate_document


def read(path):
    return load_document(path.read_text('utf-8'))


def records(path):
    return [load_document(line) for line in path.read_text('utf-8').splitlines()]


def diagnostic(path, role, run, identity, config_hash, resources):
    lines = [line.removeprefix('ARR_SERVICE_CONFIG ') for line in path.read_text('utf-8').splitlines()
             if line.startswith('ARR_SERVICE_CONFIG ')]
    assert len(lines) == 1
    d = load_document(lines[0])
    assert d['schema_version'] == 1 and d['protocol_version'] == 2
    assert d['kind'] == 'service_configuration' and d['role'] == role
    assert d['run_id'] == run and d['replica_id'] == identity
    assert d['gomaxprocs'] == resources['gomaxprocs'] != 9
    s = d['startup']
    assert s['config_sha256'] == config_hash and s['requested_resources'] == resources
    return s


def check(root):
    proof, c = read(root / 'fixture.json'), read(root / 'config.json')
    validate_document('config', c)
    assert proof['kind'] == 'service_config_functional_fixture' and proof['children_joined'] is True
    for key in ('research_results', 'resource_verified', 'h1_eligible', 'h2_eligible'):
        assert proof[key] is False
    run = proof['run_id']
    digest = hashlib.sha256((root / 'config.json').read_bytes()).hexdigest()
    ns = lambda ms: round(ms * 1_000_000)
    r = diagnostic(root / 'router.stderr', 'router', run, None, digest, c['resources']['router'])
    assert r['http'] == dict(RunID=run, Endpoints=[dict(ID=e['id'], URL=e['url']) for e in c['replicas']['endpoints']],
                             Deadline=ns(c['deadlines']['router_ms']), DialTimeout=ns(c['deadlines']['dial_ms']),
                             MaxInflight=c['router']['max_inflight'], RequestLimit=c['router']['request_limit_bytes'],
                             WorkloadProfile=c['workload']['profile'], ResponseBytes=c['workload']['response_bytes'])
    assert r['policy'] == dict(PolicyID=c['algorithm'], Variant=c['variant'], MaxInflight=c['router']['max_inflight'],
                              FeedbackPenalty=ns(c['deadlines']['router_ms']), EWMA=None, Peak=None,
                              DAE=dict(TauFast=ns(c['policy']['tau_fast_ms']), TauSlow=ns(c['policy']['tau_slow_ms']),
                                       Prior=ns(c['policy']['prior_ms']), Min=ns(c['policy']['min_ms']),
                                       Epsilon=c['policy']['epsilon'], Beta=c['policy']['beta']))
    h = c['health']
    assert r['health'] == dict(Interval=ns(h['probe_interval_ms']), Timeout=ns(h['probe_timeout_ms']),
                               Cooldown=ns(h['cooldown_ms']), Failures=h['failures'], Successes=h['successes'], Seed=c['seeds']['fault'])
    assert r['routing_seed'] == c['seeds']['routing']
    assert (r['raw_buffer_capacity'], r['observation_seed'], r['trace_fraction']) == (
        c['observations']['raw_buffer_capacity'], c['observations']['seed'], c['observations']['pair_trace_fraction'])
    physical = []
    for e in c['replicas']['endpoints']:
        identity = e['id']
        s = diagnostic(root / f'{identity}.stderr', 'replica', run, identity, digest, c['resources']['replica'])
        w = c['workload']
        assert s['pool'] == dict(ID=identity, RunID=run, Workers=c['replicas']['workers'], QueueCapacity=c['replicas']['queue_capacity'],
                                 FaultSeed=c['seeds']['fault'], Workload=dict(Profile=w['profile'], Distribution=w['distribution'],
                                 Mean=ns(w['mean_service_ms']), Short=ns(w['short_ms']), Long=ns(w['long_ms']), LongFraction=w['long_fraction'],
                                 ResponseBytes=w['response_bytes'], CPUIterations=w['cpu_iterations'], Seed=c['seeds']['workload']))
        assert s['raw_buffer_capacity'] == c['observations']['raw_buffer_capacity']
        assert s['http_write_timeout_ns'] == ns(c['deadlines']['router_ms']) + 1_000_000_000
        raw = records(root / f'{identity}.stdout')
        assert audit_replica_stream(raw, run, identity)['physical_complete'] is True
        physical.extend(row for row in raw if 'kind' not in row)
    logical, traces = records(root / 'router.stdout'), records(root / 'traces.jsonl')
    assert len(logical) == len(traces) == proof['client_count'] == 33
    for kind, rows in (('router-event', logical), ('policy-trace', traces), ('replica-event', physical)):
        for row in rows:
            validate_document(kind, row)
            assert row['run_id'] == run
    assert len(physical) == 34
    direct = read(root / 'pre-initialize-request.json')
    physical_ids = {row['request_id'] for row in physical}
    router_ids = {row['request_id'] for row in logical}
    assert len(physical_ids) == 34 and len(router_ids) == 33
    assert physical_ids == router_ids | {direct['request']['request_id']}
    before = next(row for row in physical if row['request_id'] == direct['request']['request_id'])
    assert before['captured_multiplier'] == 1 and c['initial_states'][0]['state']['service_multiplier'] == 2
    for row in read(root / 'initialization.json'):
        validate_document('timeline', row)
        assert row['outcome'] == 'applied'
    requests = read(root / 'requests.json')
    assert {row['request']['request_id'] for row in requests} == router_ids
    for row in requests + [direct]:
        validate_document('work-request', row['request'])
        validate_document('work-response', row['response'])
        assert row['status'] == 200 and row['response']['result'] == 'x' * c['workload']['response_bytes']
        assert row['response']['request_id'] == row['request']['request_id'] and row['response']['run_id'] == run
    assert all(row['outcome'] == 'success' for row in physical + logical)
    first = next(row for row in traces if row['request_id'] == f'{run}:0')
    assert all(candidate['score_seconds'] == c['policy']['prior_ms'] / 1000 for candidate in first['candidates'])
    assert all(row['observation_seed'] == c['observations']['seed'] for row in traces)
    long = next(row for row in physical if row['request_id'] == f'{run}:32')
    assert long['captured_multiplier'] == 190 and long['service_duration_ns'] >= 3_000_000_000
    print('Service config: explicit startup/runtime/hash, 33 logical + 1 direct request, cold score and >3s response independently verified; scientific flags false')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    check(parser.parse_args().input)
