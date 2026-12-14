"""Diagnostic replay for one W2 service pair on an exclusive replica boot."""
import re

from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import require


def _ns(row, key):
    value = row.get(key)
    require(type(value) is int and 0 <= value < 2**63, 'invalid '+key)
    return value


def audit_pause(control, records):
    """Inputs are strictly decoded JSONL rows. No cross-clock subtraction."""
    require(len(control) == 2 and records, 'missing pair or physical stream')
    boot = records[0]
    identity = {k: boot.get(k) for k in ('run_id', 'replica_id', 'boot_id')}
    report = audit_replica_stream(records, identity['run_id'], identity['replica_id'])
    require(len(report['boots']) == 1 and report['physical_complete'], 'incomplete or multiple boots')
    times = []
    previous_receive = previous_upper = 0
    for i, action in enumerate(('pause', 'resume')):
        row = control[i]
        require(isinstance(row, dict) and row.get('kind') == 'service_control_v1'
                and row.get('recovery') is False and _ns(row, 'http_status') == 200,
                'failed or recovery operation')
        ack, cmd = row.get('ack'), row.get('command')
        require(isinstance(ack, dict) and isinstance(cmd, dict) and isinstance(ack.get('command'), dict),
                'missing command or ACK')
        if not i:
            event = cmd.get('event_id')
            require(isinstance(event, str) and re.fullmatch('[a-f0-9]{32}-pause', event), 'invalid pair')
            pair = event[:32]
            origin = _ns(row, 'planned_ns')
        expected = identity | dict(schema_version=1, sequence=i+1, action=action, event_id=pair+'-'+action)
        for actual in (cmd, ack['command']):
            require(actual == expected and _ns(actual, 'sequence') == i+1 and _ns(actual, 'schema_version') == 1,
                    'foreign service command')
        planned = _ns(row, 'planned_ns')
        send, receive = _ns(row, 'send_ns'), _ns(row, 'receive_ns')
        require(planned == origin+i*1_250_000_000 and max(planned, previous_receive) <= send <= receive,
                'invalid controller timeline')
        if not i:
            require(receive < origin+1_250_000_000, 'late pause response')
        lower, applied, upper = (_ns(ack, k) for k in ('lower_ns', 'applied_ns', 'upper_ns'))
        require(previous_upper <= lower <= applied <= upper <= records[-1]['offset_ns'], 'boot order')
        times.append(applied)
        previous_receive, previous_upper = receive, upper
    begin, end = times
    require(end > begin, 'empty pause')
    active = {}
    for row in records[1:-1]:
        start, finish = row['start_offset_ns'], row['end_offset_ns']
        if start is None:
            continue
        require(not begin <= start < end, 'start during pause')
        if row['outcome'] == 'success':
            require(not begin <= finish < end, 'success during pause')
        overlap = max(0, min(finish, end)-max(start, begin))
        active[row['request_id']] = finish-start-overlap
    return dict(kind='functional_pause_replay', research_results=False,
                pause_ns=end-begin, active_service_ns=active)

def _read(path, limit):
    from scripts.validate_contracts import load_document
    rows = []
    with path.open('rb') as stream:
        while line := stream.readline(16385):
            require(len(rows) < limit and len(line) <= 16384 and line.endswith(b'\n'), 'record limit or framing')
            row = load_document(line.decode('utf-8'))
            require(type(row) is dict, 'expected object')
            rows.append(row)
    return rows


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control', type=Path, required=True)
    parser.add_argument('--physical', type=Path, required=True)
    args = parser.parse_args()
    result = audit_pause(_read(args.control, 2), _read(args.physical, 100000))
    print(json.dumps(result, allow_nan=False, sort_keys=True))
