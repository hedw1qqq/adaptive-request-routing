"""Independent short owned-batch audit. This is not a scientific T15 seal."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re

from tests.compose_run_check import check as check_run, read, rows
from tests.monotonic_run_check import check as check_monotonic_run
from scripts.validate_contracts import validate_document


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def check(root, interrupted=False, verify_daemon=False, recorded_root=None, monotonic=False):
    root = root.resolve()
    if recorded_root is not None:
        recorded_root = PurePosixPath(recorded_root)
        assert recorded_root.is_absolute() and '..' not in recorded_root.parts
        assert '\\' not in str(recorded_root)
    receipt = read(root / 'execution-receipt.json')
    schedule = read(root / 'batch-schedule.json')
    ledger = rows(root / 'batch-ledger.jsonl')
    assert receipt['schema_version'] == schedule['schema_version'] == 1
    assert receipt['protocol_version'] == schedule['protocol_version'] == 2
    assert receipt['kind'] == ('functional_monotonic_batch_execution' if monotonic else 'functional_batch_execution')
    reference = None
    if monotonic:
        validate_document('batch-monotonic-execution', receipt)
        reference = read(root / 'producer-reference.json')
        validate_document('producer-monotonic-reference', reference)
    else:
        assert 'clock_source' not in receipt and not (root / 'producer-reference.json').exists()
    assert schedule['kind'] == 'functional_fixture_batch_schedule'
    assert receipt['artifact_io_success'] is True
    assert receipt['status'] == ('aborted' if interrupted else 'completed')
    assert all(receipt[key] is False for key in ('research_results', 'h1_eligible', 'h2_eligible'))
    assert not schedule['research_results'] and not schedule['execution_authorized']
    assert receipt['external_invalid_attempts'] == 0
    assert receipt['blocks_observed'] == (0 if interrupted else len(schedule['blocks']))
    assert receipt['schedule_sha256'] == digest(root / 'batch-schedule.json')
    assert set(receipt['artifact_sha256']) == {'batch-schedule.json', 'batch-ledger.jsonl'} | ({'producer-reference.json'} if monotonic else set())
    for name, value in receipt['artifact_sha256'].items():
        assert re.fullmatch('[0-9a-f]{64}', value) and digest(root / name) == value
    limits = schedule['limits']
    assert schedule['worst_wall_ms'] <= limits['wall_budget_ms']
    assert schedule['worst_artifact_bytes'] <= limits['artifact_budget_bytes']
    assert all(not block['jobs'] and block['functional_runs'] for block in schedule['blocks'])
    # This oracle deliberately covers one two-run fixture, not arbitrary studies.
    assert len(schedule['blocks']) == 1 and schedule['runs'] == 2
    assert schedule['worst_run_attempts'] == 4
    assert len(schedule['blocks'][0]['functional_runs']) == 2
    expected_rows = [('assigned', 0), ('finished', 0), ('assigned', 1), ('finished', 1)]
    if not interrupted:
        expected_rows.append(('block_attempt_finished', -1))
    assert [(row['phase'], row['job_index']) for row in ledger] == expected_rows
    assert all(row['block_index'] == 0 and row['attempt'] == 1 for row in ledger)
    assigned, finished, identities = {}, set(), set()
    dispatched = 0
    for row in ledger:
        assert row['schema_version'] == 1 and row['protocol_version'] == 2
        assert row['batch_id'] == receipt['batch_id']
        key = (row['block_index'], row['attempt'], row['job_index'])
        if row['phase'] == 'assigned':
            a = row['assignment']
            assert key not in assigned and a['canonical_job'] is None
            assert key == (a['block_index'], a['attempt'], a['job_index'])
            assert a['attempt'] == 1 and a['job_index'] == dispatched
            assert re.fullmatch('br_[0-9a-f]{32}', a['run_id'])
            assert re.fullmatch('arr-run-[0-9a-f]{12}', a['project'])
            assert a['run_id'] == row['run_id'] and a['run_id'] not in identities and a['project'] not in identities
            identities.update((a['run_id'], a['project']))
            run_root = root / 'runs' / a['run_id']
            if recorded_root is None:
                assert Path(a['directory']).resolve() == run_root
            else:
                # Explicit archive/UNC mapping. All IO still stays under root;
                # this only compares the original POSIX directory identity.
                assert a['directory'] == str(recorded_root / 'runs' / a['run_id'])
            assert a['limits'] == {'run_timeout_ms': limits['run_timeout_ms'], 'cleanup_timeout_ms': limits['cleanup_timeout_ms'], 'artifact_budget_bytes': limits['per_run_artifact_bytes']}
            original = schedule['blocks'][a['block_index']]['functional_runs'][a['job_index']]
            resolution = a['resolution']
            assert resolution['config'] == original['config']
            original_plan = dict(original['load_plan'], run_id=a['run_id'])
            assert resolution['load_plan'] == original_plan
            assert read(run_root / 'resolution.json') == resolution
            assert read(run_root / 'resolved-config.json') == resolution['config']
            assert read(run_root / 'load-plan.json') == resolution['load_plan']
            assigned[key] = (a, run_root)
            dispatched += 1
        elif row['phase'] == 'finished':
            assert key in assigned and key not in finished
            a, run_root = assigned[key]
            assert row['run_id'] == a['run_id'] and row['receipt_sha256'] == digest(run_root / 'execution-receipt.json')
            is_aborted = interrupted and a['job_index'] == 1
            assert row['verdict']['kind'] == ('fatal' if is_aborted else 'observed')
            proof = read(run_root / 'execution-receipt.json')
            assert proof['run_id'] == a['run_id'] and proof['project'] == a['project']
            size = (run_root / 'execution-receipt.json').stat().st_size + sum((run_root / name).stat().st_size for name in proof['artifact_sha256'])
            assert size <= limits['per_run_artifact_bytes']
            if monotonic:
                assert read(run_root / 'producer-reference.json') == reference
                check_monotonic_run(run_root, compose=True, interrupted=is_aborted, verify_daemon=verify_daemon)
            else:
                check_run(run_root, 'interrupt' if is_aborted else 'normal', verify_daemon)
            finished.add(key)
        elif row['phase'] == 'block_attempt_finished':
            assert not interrupted and row['verdict']['kind'] == 'observed'
            expected = len(schedule['blocks'][row['block_index']]['functional_runs'])
            assert sum(k[0] == row['block_index'] for k in finished) == expected
        else:
            raise AssertionError(f'unexpected fixture ledger phase: {row["phase"]}')
    assert len(assigned) == len(finished) == receipt['runs_attempted'] == 2
    assert sum(path.stat().st_size for path in root.iterdir() if path.is_file()) <= schedule['metadata_reserve_bytes']
    assert {path.name for path in (root / 'runs').iterdir()} == {a['run_id'] for a, _ in assigned.values()}
    print(f'{root.name}: 2 owned serial runs, durable identities/limits/receipt hashes, partial={interrupted}; no scientific seal')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--interrupt', action='store_true')
    parser.add_argument('--verify-daemon', action='store_true')
    parser.add_argument('--monotonic', action='store_true', help='require explicit SDK parent and children')
    parser.add_argument('--recorded-root', help='original absolute POSIX batch root when auditing a mapped archive/UNC path')
    args = parser.parse_args()
    check(args.input, args.interrupt, args.verify_daemon, args.recorded_root, args.monotonic)
