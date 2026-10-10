"""Validate Go-exported synthetic control fixtures with the Python contract."""
import argparse
import json
from pathlib import Path

from scripts.validate_contracts import load_document, validate_document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    expected = {'real-replica': 8, 'canceled-events': 2, 'process-fake': 2}
    expected.update({f'invalid-{v}': 4 for v in (
        'status', 'missing', 'duplicate', 'echo', 'run', 'event', 'state-event',
        'multiplier', 'probability', 'timestamp', 'negative',
        'mime', 'oversized', 'trailing', 'null', 'case')})
    rows = []
    for name, count in expected.items():
        path = args.input / f'{name}.jsonl'
        events = [validate_document('timeline', load_document(line))
                  for line in path.read_text('utf-8').splitlines()]
        if len(events) != count:
            raise ValueError(f'fixture count mismatch: {name}')
        rows.extend(events)
    assert {e['outcome'] for e in rows} == {'applied', 'failed'}
    assert {e['phase'] for e in rows} == {'initialization', 'measurement'}
    assert {e['action'] for e in rows} == {'state', 'stop', 'start'}
    assert {e['attempted'] for e in rows} == {True, False}
    assert any(e['anchor_uncertainty_ns'] is None for e in rows)
    assert any(e['anchor_uncertainty_ns'] is not None for e in rows)
    print(json.dumps(dict(synthetic_fixture=True, research_results=False,
                          timeline_files=len(expected), timeline_records=len(rows))))


if __name__ == '__main__':
    main()
