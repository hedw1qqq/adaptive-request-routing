"""Independent audit of retained functional owned runs; never a T15 seal."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

from scripts.replica_observation import audit_replica_stream
from scripts.compose_functional import parse_generator_output
from scripts.validate_contracts import load_document, validate_document
from scripts.runtime_collection import FILES as runtime_files, audit_reader as audit_runtime_reader
from scripts.verify_run import RunReader
from scripts.environment_observation import FILES as environment_files, audit_reader as audit_environment_reader
from scripts.engine_collection import FILES as engine_files, audit_reader as audit_engine_reader
from tests.runtime_resources_check import check as check_runtime_resources


def read(path):
    return load_document(path.read_text('utf-8'))


def rows(path):
    return [load_document(line) for line in path.read_text('utf-8').splitlines()]


def check(root, mode, verify_daemon=False):
    proof = read(root / 'execution-receipt.json')
    validate_document('compose-execution', proof)
    c = read(root / 'resolved-config.json')
    validate_document('config', c)
    assert proof['kind'] == 'owned_compose_functional_execution'
    assert proof['schema_version'] == 1 and proof['protocol_version'] == 2
    assert proof['status'] == ('aborted' if mode == 'interrupt' else 'completed')
    assert proof['cleanup_verified'] is True and proof['artifact_io_success'] is True
    assert proof['settings_requests_verified'] is True and proof['readiness_verified'] is True
    for key in ('research_results', 'resource_verified', 'source_verified', 'h1_eligible',
                'h2_eligible', 'physical_complete', 'measurement_completion_verified'):
        assert proof[key] is False
    run = proof['run_id']
    for name, digest in proof['artifact_sha256'].items():
        assert Path(name).name == name and re.fullmatch('[0-9a-f]{64}', digest)
        h = hashlib.sha256()
        with (root / name).open('rb') as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b''):
                h.update(chunk)
        assert h.hexdigest() == digest, name
    required = {'resolution.json', 'resolved-config.json', 'load-plan.json', 'compose.json',
                'ownership.jsonl', 'settings.json', 'startup-observations.jsonl', 'timeline.jsonl',
                'producer-anchor.json', 'producer-binding.json', 'client-events.jsonl',
                'router.stdout', 'router.stderr', 'health-events.jsonl', 'policy-traces.jsonl'}
    assert required <= proof['artifact_sha256'].keys()
    assert runtime_files <= proof['artifact_sha256'].keys()
    app_runtime = audit_runtime_reader(RunReader(root, proof['artifact_sha256'], 200000), proof)
    assert app_runtime['status'] in ('pass', 'unknown')
    assert all(app_runtime[key] is False for key in ('runtime_verified', 'resource_verified', 'research_results'))
    assert environment_files <= proof['artifact_sha256'].keys()
    assert engine_files <= proof['artifact_sha256'].keys()
    engine = audit_engine_reader(RunReader(root, proof['artifact_sha256'], 200000), proof)
    assert engine['status'] in ('pass', 'unknown')
    assert all(engine[key] is False for key in ('runtime_verified', 'resource_verified', 'research_results'))
    check_runtime_resources(RunReader(root, proof['artifact_sha256'], 200000), proof)
    environment = audit_environment_reader(RunReader(root, proof['artifact_sha256'], 200000), proof)
    assert environment['status'] in ('pass', 'unknown')
    assert all(environment[key] is False for key in ('runtime_verified', 'resource_verified', 'research_results'))
    assert read(root / 'input' / 'resolved-config.json') == c
    assert read(root / 'input' / 'load-plan.json') == read(root / 'load-plan.json')
    if 'input/prometheus.json' in read(root / 'compose.json')['services']['prometheus']['volumes'][0]['source']:
        assert read(root / 'input' / 'prometheus.json') == read(root / 'prometheus.json')
    ownership, spec = rows(root / 'ownership.jsonl'), read(root / 'compose.json')
    assert ownership[0]['phase'] == 'creation_intent'
    assert ownership[-1]['phase'] == 'removed' and ownership[-1]['cleanup_verified'] is True
    assert ownership[-1]['container_ids'] == ownership[-1]['network_ids'] == {}
    created = [r for r in ownership if r['phase'] == 'created']
    assert len(created) == 1 and created[0]['creation_verified'] is True
    names = {'router', 'generator', 'clock-relay', 'prometheus', 'grafana'} | {
        e['id'] for e in c['replicas']['endpoints']}
    assert set(spec['services']) == set(created[0]['container_ids']) == names
    assert set(created[0]['network_ids']) == {'data', 'clock', 'control'}
    identities = list(created[0]['container_ids'].values()) + list(created[0]['network_ids'].values())
    assert len(set(identities)) == len(names) + 3
    assert all(re.fullmatch('[0-9a-f]{64}', identity) for identity in identities)
    for row in ownership:
        assert row['project'] == proof['project'] and row['run_id'] == run
        assert row['context'] == ownership[0]['context'] and row['daemon_id'] == ownership[0]['daemon_id']
    settings = read(root / 'settings.json')
    assert len(settings) == len(names) and {r['service'] for r in settings} == names
    for row in settings:
        want = spec['services'][row['service']]
        assert row['container_id'] == created[0]['container_ids'][row['service']]
        assert (row['cpu_set'], row['memory_bytes'], row['pids_limit'], row['user'], row['read_only']) == (
            want['cpuset'], want['mem_limit'], want['pids_limit'], want['user'], want['read_only'])
        assert row['env_gomaxprocs'] == want['environment']['GOMAXPROCS']
        from scripts.runtime_resources import cpu_bandwidth_request
        assert cpu_bandwidth_request(row,want)['status']==('pass' if 'cpu_bandwidth' in row else 'unknown')
    diagnostics = rows(root / 'startup-observations.jsonl')
    assert len(diagnostics) == c['replicas']['count'] + 1
    digest = hashlib.sha256((root / 'resolved-config.json').read_bytes().rstrip(b'\n')).hexdigest()
    observed = set()
    for d in diagnostics:
        assert d['run_id'] == run and d['kind'] == 'service_configuration'
        identity = d['replica_id'] or 'router'
        assert identity not in observed
        observed.add(identity)
        resource = c['resources']['router' if identity == 'router' else 'replica']
        assert d['gomaxprocs'] == resource['gomaxprocs']
        assert d['startup']['requested_resources'] == resource
        assert d['startup']['config_sha256'] == digest
        saved = [load_document(line.removeprefix('ARR_SERVICE_CONFIG '))
                 for line in (root / f'{identity}.stderr').read_text('utf-8').splitlines()
                 if line.startswith('ARR_SERVICE_CONFIG ')]
        assert saved and all(row == d for row in saved)
    assert observed == {'router'} | {e['id'] for e in c['replicas']['endpoints']}
    clients, logical = rows(root / 'client-events.jsonl'), rows(root / 'router.stdout')
    assert len(clients) == proof['client_events'] > 0
    for schema, events in (('client-event', clients), ('router-event', logical),
                           ('policy-trace', rows(root / 'policy-traces.jsonl')),
                           ('timeline', rows(root / 'timeline.jsonl'))):
        for row in events:
            validate_document(schema, row)
            assert row['run_id'] == run
    assert len({r['request_id'] for r in clients}) == len(clients)
    assert len({r['request_id'] for r in logical}) == len(logical)
    physical = {e['id']: audit_replica_stream(rows(root / (e['id'] + '.stdout')), run, e['id'])
                for e in c['replicas']['endpoints']}
    binding = read(root / 'producer-binding.json')
    validate_document('producer-binding', binding)
    validate_document('producer-anchor', read(root / 'producer-anchor.json'))
    assert binding['producer'] == read(root / 'producer-anchor.json')
    assert binding['producer']['run_id'] == run
    assert binding['clock_error_bound_ns'] is None and not binding['h1_eligible'] and not binding['h2_eligible']
    timeline = rows(root / 'timeline.jsonl')
    assert sum(r['phase'] == 'initialization' and r['outcome'] == 'applied' for r in timeline) == c['replicas']['count']
    if mode != 'interrupt':
        assert {r['request_id'] for r in clients} == {r['request_id'] for r in logical}
        summary = read(root / 'generator-summary.json')
        validate_document('generator-summary', summary)
        raw_clients, raw_summary = parse_generator_output((root / 'k6.stdout').read_bytes())
        assert raw_clients == clients and raw_summary == summary
        assert summary['run_id'] == run and summary['terminal'] == len(clients)
        assert all(r['outcome'] == 'applied' for r in timeline)
        states = rows(root / 'generator-states.jsonl')
        terminal = states[-1]['inspection']['container']
        assert terminal['status'] == 'exited' and terminal['exit_code'] == 0
        if mode == 'faults':
            assert [r['action'] for r in timeline if r['phase'] == 'measurement'] == ['state', 'state', 'stop', 'start']
            assert len(physical['replica-4']['boots']) == 2
    else:
        assert proof['failure_reason'] == 'parent_canceled'
        assert any(not r['attempted'] for r in timeline if r['phase'] == 'measurement')
    if verify_daemon:
        base = ['docker', '--context', ownership[0]['context']]
        def command(args):
            return subprocess.run(base + args, check=True, capture_output=True, timeout=15).stdout.decode('utf-8').strip()
        assert load_document(command(['info', '--format', '{{json .ID}}'])) == ownership[0]['daemon_id']
        selector = 'label=com.docker.compose.project=' + proof['project']
        assert not command(['ps', '-aq', '--no-trunc', '--filter', selector])
        assert not command(['network', 'ls', '-q', '--no-trunc', '--filter', selector])
    print(f'Owned run {mode}: {len(clients)} clients, {len(proof["artifact_sha256"])} hashes, raw/identity/timeline/cleanup verified; scientific flags false')
    return physical


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--mode', choices=['normal', 'faults', 'interrupt'], default='normal')
    parser.add_argument('--verify-daemon', action='store_true')
    args = parser.parse_args()
    check(args.input, args.mode, args.verify_daemon)
