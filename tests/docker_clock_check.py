"""Actual private Docker relay -> host clock audit; never precision evidence."""
import argparse
from pathlib import Path

from scripts.validate_contracts import load_document, validate_document
from tests.docker_producer_check import check_case, read_json


def check_networks(directory, proof):
    clock, control = read_json(directory / 'network.json'), read_json(directory / 'control-network.json')
    for data, identity, internal in ((clock, proof['network_id'], True), (control, proof['control_network_id'], False)):
        assert data['id'] == identity and data['internal'] is internal
        assert data['project'] == proof['project'] and data['run'] == proof['run_id']
    assert set(control['containers']) == {proof['helper_id']}
    assert proof['helper_id'] in clock['containers']
    assert set(clock['containers']) <= {proof['helper_id'], proof['container_id']}
    if proof['mode'] == 'complete':
        assert set(clock['containers']) == {proof['helper_id'], proof['container_id']}
    states = read_json(directory / 'helper-states.json')
    assert [row['status'] for row in states] == ['created', 'running', 'exited']
    for state in states:
        assert state['container_id'] == proof['helper_id']
        assert state['project'] == proof['project'] and state['run_id'] == proof['run_id']
        assert state['role'] == state['service'] == 'clock-relay'
        assert state['restart_policy'] == 'no' and state['restart_count'] == 0
        assert state['image_id'] == states[0]['image_id']
        assert state['running'] == (state['status'] == 'running')
    assert states[0]['started_utc'] == '0001-01-01T00:00:00Z'
    assert states[1]['started_utc'] == states[2]['started_utc'] != states[0]['started_utc']
    assert states[-1]['exit_code'] == 0 and states[-1]['finished_utc'] != states[0]['started_utc']
    ports = states[1]['admin_bindings']
    assert len(ports) == 1 and ports[0]['HostIp'] == '127.0.0.1' and int(ports[0]['HostPort']) > 0
    assert proof['forwarder_joined'] is True and proof['reader_joined'] is True
    for key in ('research_results', 'h1_eligible', 'h2_eligible', 'measurement_completion_verified'):
        assert proof[key] is False


def check_binding(directory, proof):
    binding = read_json(directory / 'producer-binding.json')
    validate_document('producer-binding', binding)
    assert binding['warmup_ns'] == 0
    assert binding['clock_error_bound_ns'] is None
    assert binding['h1_eligible'] is False and binding['h2_eligible'] is False
    records = [load_document(line) for line in (directory / 'records.jsonl').read_text('utf-8').splitlines()]
    source = records[0]['payload']
    assert binding['producer'] == source and source['run_id'] == proof['run_id']
    probes, host = source['clock_probes'], binding['host_probes']
    assert len(probes) == len(host) == 3
    origin = source['scenario_start_unix_ms']
    lower = 0
    upper = min(binding['host_receipt_offset_ns'], binding['host_receipt_offset_ns'] - (source['observed_unix_ms'] - origin) * 1_000_000 + 2_000_000)
    for i, (p, h) in enumerate(zip(probes, host)):
        assert p['probe_id'] == h['probe_id'] == f'p{i}'
        assert p['sent_unix_ms'] == h['sent_unix_ms']
        assert 0 <= h['received_offset_ns'] <= h['sending_offset_ns'] <= binding['host_receipt_offset_ns']
        lower = max(lower, h['sending_offset_ns'] + (origin - p['received_unix_ms']) * 1_000_000 - 2_000_000)
        upper = min(upper, h['received_offset_ns'] + (origin - p['sent_unix_ms']) * 1_000_000 + 2_000_000)
    assert lower <= upper
    assert (lower, upper, upper - lower) == (binding['conditional_lower_ns'], binding['conditional_upper_ns'], binding['conditional_interval_width_ns'])
    # Diagnostic UTC can diverge from monotonic offsets; never make it a clock
    # calibration or require it to recompute the conditional causal interval.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    root = parser.parse_args().input
    complete = root / 'complete'
    check_case(complete, 'complete', 'docker_clock_functional_fixture', 3)
    proof = read_json(complete / 'fixture.json')
    check_networks(complete, proof)
    check_binding(complete, proof)
    failed = root / 'setup-fail'
    proof = read_json(failed / 'fixture.json')
    assert proof['kind'] == 'docker_clock_functional_fixture' and proof['mode'] == 'setup-fail'
    assert proof['client_count'] == proof['summary_count'] == 0
    assert (failed / 'records.jsonl').read_bytes() == b''
    assert not (failed / 'producer-binding.json').exists()
    raw = (failed / 'stdout.log').read_text('utf-8')
    assert raw and 'ARR_ANCHOR ' not in raw and 'ARR_EVENT ' not in raw
    check_networks(failed, proof)
    states = [load_document(line) for line in (failed / 'states.jsonl').read_text('utf-8').splitlines()]
    assert states[0]['inspection']['container']['status'] == 'created'
    assert states[-1]['inspection']['container']['status'] == 'exited'
    assert states[-1]['inspection']['container']['exit_code'] != 0
    assert all(s['inspection']['container']['run_id'] == proof['run_id'] and s['inspection']['container']['container_id'] == proof['container_id'] for s in states)
    print('Private container clock: 3 owned probes and interval independently verified; bad credential admitted zero work; accuracy remains unknown')


if __name__ == '__main__':
    main()
