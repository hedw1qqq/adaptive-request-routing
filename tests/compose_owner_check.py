"""Independent owned creation/deletion ledger audit; no workload results."""
import argparse
from pathlib import Path
import re
import subprocess

from scripts.validate_contracts import load_document, validate_document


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
