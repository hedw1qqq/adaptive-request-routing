"""Independent raw/structured audit of actual Docker k6 lifecycle fixtures."""
import argparse
import re
from pathlib import Path

from scripts.validate_contracts import load_document, validate_document


def read_json(path):
    return load_document(path.read_text('utf-8'))


def check_case(directory, mode, expected_kind='docker_producer_functional_fixture', expected_probes=0):
    proof = read_json(directory / 'fixture.json')
    assert proof['kind'] == expected_kind
    assert proof['schema_version'] == 1 and proof['protocol_version'] == 2
    assert proof['mode'] == mode and proof['reader_joined'] is True
    for key in ('research_results', 'h1_eligible', 'h2_eligible', 'measurement_completion_verified'):
        assert proof[key] is False, key
    assert re.fullmatch(r'[0-9a-f]{64}', proof['container_id'])
    assert re.fullmatch(r'sha256:[0-9a-f]{64}', proof['image_id'])
    token = proof['project'].removeprefix('arr-functional-')
    assert re.fullmatch(r'[0-9a-f]{12}', token)
    assert proof['run_id'] == 'functional_' + token
    records = [load_document(line) for line in (directory / 'records.jsonl').read_text('utf-8').splitlines()]
    actual = []
    for line in (directory / 'stdout.log').read_text('utf-8').splitlines():
        message = line
        if line.startswith('{'):
            envelope = load_document(line)
            assert envelope['level'] not in ('error', 'fatal', 'panic')
            message = envelope['msg']
        for prefix, kind in (('ARR_ANCHOR ', 'anchor'), ('ARR_EVENT ', 'client'), ('ARR_SUMMARY ', 'summary')):
            if message.startswith(prefix):
                actual.append({'kind': kind, 'payload': load_document(message[len(prefix):])})
                break
        else:
            assert not message.startswith('ARR_'), 'unknown observation'
    assert records == actual, 'raw bytes and extracted observations disagree'
    assert records and records[0]['kind'] == 'anchor'
    clients, summaries, identities = [], [], set()
    for row in records:
        assert set(row) == {'kind', 'payload'}
        kind, event = row['kind'], row['payload']
        validate_document({'anchor': 'producer-anchor', 'client': 'client-event', 'summary': 'generator-summary'}[kind], event)
        assert event['run_id'] == proof['run_id']
        if kind == 'anchor':
            assert row is records[0] and len(event['clock_probes']) == expected_probes
        elif kind == 'client':
            assert not summaries and event['request_id'] not in identities
            identities.add(event['request_id'])
            assert event['outcome'] == 'transport_error', 'isolated endpoint must retain failed attempts'
            assert event['status'] is None and event['replica_id'] is None
            clients.append(event)
        else:
            summaries.append(event)
            assert row is records[-1]
    assert len(clients) == proof['client_count']
    assert len(summaries) == proof['summary_count']
    if mode == 'complete':
        assert len(clients) >= 50 and len(summaries) == 1
        for key in ('actual', 'terminal', 'iterations'):
            assert summaries[0][key] == len(clients)
    else:
        assert not summaries, 'interruption must retain partial observations'
    states = [load_document(line) for line in (directory / 'states.jsonl').read_text('utf-8').splitlines()]
    assert len(states) == 3
    assert [s['inspection']['container']['status'] for s in states] == ['created', 'running', 'exited']
    generations = []
    for state in states:
        assert set(state) == {'inspection', 'context', 'daemon_id', 'observed_utc'}
        inspection, container = state['inspection'], state['inspection']['container']
        assert container['container_id'] == proof['container_id']
        assert container['project'] == proof['project'] and container['run_id'] == proof['run_id']
        assert container['image_id'] == proof['image_id']
        assert container['service'] == container['role'] == 'generator'
        assert container['oneoff'].lower() == 'false' and container['restart_policy'] == 'no'
        assert container['restart_count'] == 0 and not container['paused'] and not container['restarting']
        assert container['running'] == (container['status'] == 'running')
        assert not inspection['tty'] and not inspection['auto_remove']
        assert inspection['path'] == 'k6' and inspection['log_driver'] == 'json-file'
        assert inspection['log_options_empty'] is True
        generations.append(container['started_utc'])
        assert state['context'] == states[0]['context'] and state['daemon_id'] == states[0]['daemon_id']
    assert generations[0] == '0001-01-01T00:00:00Z'
    assert generations[1] == generations[2] != generations[0]
    assert states[-1]['inspection']['container']['finished_utc'] != generations[0]
    assert (states[-1]['inspection']['container']['exit_code'] == 0) == (mode == 'complete')
    print(f'{mode}: {len(clients)} actual client observations; raw/ownership/lifecycle verified; scientific gates false')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    for mode in ('complete', 'cancel'):
        check_case(args.input / mode, mode)


if __name__ == '__main__':
    main()
