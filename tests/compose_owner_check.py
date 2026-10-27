"""Independent owned creation/deletion ledger audit; no workload results."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

from scripts.validate_contracts import load_document, validate_document
from scripts.engine_stats_observation import audit_engine_stats


def check_stats(root, proof, created, spec):
    stats_proof = read(root / 'engine-stats-proof.json')
    payload = (root / 'engine-stats.jsonl').read_bytes()
    assert set(stats_proof) == {'schema_version', 'protocol_version', 'kind', 'run_id',
                                'project', 'rows', 'sha256', 'research_results',
                                'runtime_verified', 'resource_verified'}
    assert stats_proof['schema_version'] == 1 and stats_proof['protocol_version'] == 2
    assert stats_proof['kind'] == 'owned_engine_stats_fixture' and stats_proof['rows'] == 8
    assert stats_proof['run_id'] == proof['run_id'] and stats_proof['project'] == proof['project']
    assert stats_proof['sha256'] == hashlib.sha256(payload).hexdigest()
    assert all(stats_proof[k] is False for k in ('research_results', 'runtime_verified', 'resource_verified'))
    assert payload.endswith(b'\n')
    samples = [load_document(line.decode('utf-8')) for line in payload.splitlines()]
    components = ('generator', 'clock-relay', 'prometheus', 'grafana')
    settings = read(root / 'settings.json')
    images = {r['service']: r['image_id'] for r in settings}
    assert len(images) == len(settings)
    assert len(samples) == 8 and [r['target']['component'] for r in samples] == list(components) * 2
    previous = {}
    for row in samples:
        report = audit_engine_stats(row)
        component = row['target']['component']
        assert row['run_id'] == proof['run_id'] and row['project'] == proof['project']
        assert row['context'] == created['context'] and row['daemon_id'] == created['daemon_id']
        assert row['target']['container_id'] == created['container_ids'][component]
        assert row['target']['image_id'] == images[component]
        requested_image = spec['services'][component]['image']
        if requested_image.startswith('sha256:'):
            assert row['target']['image_id'] == requested_image
        assert row['target']['role'] == component
        if component == 'generator':
            assert report['status'] == 'unknown' and row['failure'] == 'not_running'
            assert row['container_before']['status'] == 'created' and row['values'] is None
            assert row['expected_generation'] == '' and row['request_path'] == ''
        else:
            assert report['status'] in ('pass', 'unknown') and row['values'] is not None
            prior = previous.get(component)
            if prior is not None:
                assert row['expected_generation'] == prior['expected_generation']
                assert row['endpoint_sha256'] == prior['endpoint_sha256']
                for key in ('cpu_seconds', 'throttled_seconds'):
                    left, right = prior['values'][key], row['values'][key]
                    if left is not None and right is not None:
                        assert right >= left
            previous[component] = row
    return samples


def read(path):
    return load_document(path.read_text('utf-8'))


def check(root, verify_daemon=False):
    proof = read(root / 'fixture.json')
    config = read(root / 'input' / 'resolved-config.json')
    validate_document('config', config)
    rows, spec = read(root / 'ownership.json'), read(root / 'compose.json')
    assert proof['kind'] == 'owned_compose_creation_fixture' and proof['created_services'] == 9
    for flag in ('research_results', 'resource_verified', 'source_verified', 'h1_eligible', 'h2_eligible'):
        assert proof[flag] is False
    assert rows[0]['phase'] == 'creation_intent' and not rows[0]['creation_verified']
    assert rows[-1]['phase'] == 'removed' and rows[-1]['cleanup_verified'] is True
    assert rows[-1]['container_ids'] == rows[-1]['network_ids'] == {}
    created = [r for r in rows if r['phase'] == 'created']
    assert len(created) == 1 and created[0]['creation_verified'] is True
    names = {'router', 'generator', 'clock-relay', 'prometheus', 'grafana'} | {
        e['id'] for e in config['replicas']['endpoints']}
    assert set(spec['services']) == set(created[0]['container_ids']) == names
    assert set(created[0]['network_ids']) == {'data', 'clock', 'control'}
    ids = list(created[0]['container_ids'].values()) + list(created[0]['network_ids'].values())
    assert len(set(ids)) == 12 and all(re.fullmatch('[0-9a-f]{64}', s) for s in ids)
    assert {r['phase'].removeprefix('started_') for r in rows if r['phase'].startswith('started_')} == names - {'generator'}
    assert len(rows) == 11
    check_stats(root, proof, created[0], spec)
    for row in rows:
        assert row['schema_version'] == 1 and row['protocol_version'] == 2
        assert row['project'] == proof['project'] and row['run_id'] == proof['run_id']
        assert row['context'] == rows[0]['context'] and row['daemon_id'] == rows[0]['daemon_id']
    assert spec['networks']['clock']['internal'] is True
    assert spec['services']['generator']['networks'] == ['data', 'clock']
    assert spec['services']['clock-relay']['networks'] == ['clock', 'control']
    if (root / 'settings.json').exists():
        settings = read(root / 'settings.json')
        assert {r['service'] for r in settings} == names and len(settings) == len(names)
        for row in settings:
            want = spec['services'][row['service']]
            assert row['container_id'] == created[0]['container_ids'][row['service']]
            assert (row['cpu_set'], row['memory_bytes'], row['pids_limit'], row['user'], row['read_only']) == (
                want['cpuset'], want['mem_limit'], want['pids_limit'], want['user'], want['read_only'])
            assert row['env_gomaxprocs'] == want['environment']['GOMAXPROCS']
            assert set(row['networks']) == {proof['project'] + '-' + n for n in want['networks']}
            assert isinstance(row['source_paths_match'], bool) and 'env' not in row
            from scripts.runtime_resources import cpu_bandwidth_request
            assert cpu_bandwidth_request(row,want)['status']==('pass' if 'cpu_bandwidth' in row else 'unknown')
    for service, value in spec['services'].items():
        assert value['labels']['io.arr.run-id'] == proof['run_id']
        if service in ('generator', 'clock-relay'):
            assert value['environment']['ARR_CLOCK_TOKEN'] == '${ARR_CLOCK_TOKEN:?required}'
        for port in value.get('ports', []):
            assert port.startswith('127.0.0.1:')
        if service == 'router' or service.startswith('replica-'):
            assert '--config=/data/resolved-config.json' in value['command']
            assert not any(a.startswith('--policy=') or a.startswith('--routing-seed=') for a in value['command'])
            assert value['volumes'][0]['read_only'] is True
    if verify_daemon:
        base = ['docker', '--context', rows[0]['context']]
        def command(args):
            return subprocess.run(base + args, check=True, capture_output=True, timeout=15).stdout.decode('utf-8').strip()
        assert load_document(command(['info', '--format', '{{json .ID}}'])) == rows[0]['daemon_id']
        selector = 'label=com.docker.compose.project=' + proof['project']
        assert not command(['ps', '-aq', '--no-trunc', '--filter', selector])
        assert not command(['network', 'ls', '-q', '--no-trunc', '--filter', selector])
    print('Owned Compose: 9 services/3 networks, 8 starts with fresh generator, immutable identity ledger and cleanup verified; scientific/resource/source flags false')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--verify-daemon', action='store_true')
    args = parser.parse_args()
    check(args.input, args.verify_daemon)
