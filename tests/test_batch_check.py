"""Synthetic batch metadata probes; never scientific or Docker observations."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.batch_check import check, digest


def fixture(root, mutation=None):
    limits = dict(run_timeout_ms=1000, cleanup_timeout_ms=1000,
                  per_run_artifact_bytes=65536, wall_budget_ms=1000000,
                  artifact_budget_bytes=1000000)
    original = dict(config={'fixture': 'expected'}, load_plan={'run_id': 'original'})
    schedule = dict(schema_version=1, protocol_version=2,
                    kind='functional_fixture_batch_schedule', research_results=False,
                    execution_authorized=False, runs=2, worst_run_attempts=4,
                    worst_wall_ms=10000, worst_artifact_bytes=300000,
                    metadata_reserve_bytes=65536, limits=limits,
                    blocks=[dict(jobs=[], functional_runs=[deepcopy(original), deepcopy(original)])])
    ledger = []
    for job in range(2):
        run = f'br_{job+1:032x}'
        project = f'arr-run-{job+1:012x}'
        run_root = root / 'runs' / run
        run_root.mkdir(parents=True)
        resolution = dict(config=deepcopy(original['config']),
                          load_plan=dict(original['load_plan'], run_id=run))
        for name, value in [('resolution.json', resolution), ('resolved-config.json', resolution['config']),
                            ('load-plan.json', resolution['load_plan'])]:
            (run_root / name).write_text(json.dumps(value), 'utf-8')
        proof = dict(run_id=run, project=project, artifact_sha256={})
        (run_root / 'execution-receipt.json').write_text(json.dumps(proof), 'utf-8')
        assignment = dict(block_index=0, attempt=1, job_index=job, canonical_job=None,
                          run_id=run, project=project, directory=str(run_root),
                          resolution=resolution, limits=dict(run_timeout_ms=1000,
                          cleanup_timeout_ms=1000, artifact_budget_bytes=65536))
        header = dict(schema_version=1, protocol_version=2, batch_id='fixture',
                      block_index=0, attempt=1, job_index=job, run_id=run)
        ledger.append(dict(header, phase='assigned', assignment=assignment))
        ledger.append(dict(header, phase='finished', verdict=dict(kind='observed'),
                           receipt_sha256=digest(run_root / 'execution-receipt.json')))
    ledger.append(dict(schema_version=1, protocol_version=2, batch_id='fixture',
                       block_index=0, attempt=1, job_index=-1,
                       phase='block_attempt_finished', verdict=dict(kind='observed')))
    if mutation:
        mutation(schedule, ledger)
    (root / 'batch-schedule.json').write_text(json.dumps(schedule), 'utf-8')
    (root / 'batch-ledger.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in ledger), 'utf-8')
    hashes = {name: digest(root / name) for name in ('batch-schedule.json', 'batch-ledger.jsonl')}
    receipt = dict(schema_version=1, protocol_version=2, kind='functional_batch_execution',
                   batch_id='fixture', artifact_io_success=True, status='completed',
                   research_results=False, h1_eligible=False, h2_eligible=False,
                   external_invalid_attempts=0, blocks_observed=1, runs_attempted=2,
                   schedule_sha256=hashes['batch-schedule.json'], artifact_sha256=hashes)
    (root / 'execution-receipt.json').write_text(json.dumps(receipt), 'utf-8')


class BatchAuditTests(unittest.TestCase):
    def probe(self, mutation=None, run_mutation=None, should_fail=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root, mutation)
            if run_mutation:
                run_mutation(next((root / 'runs').iterdir()))
            # Isolate metadata consistency; no forged run is certified as real.
            with patch('tests.batch_check.check_run'):
                if should_fail:
                    with self.assertRaises(AssertionError):
                        check(root)
                else:
                    check(root)

    def test_complete_metadata(self):
        self.probe()

    def test_sdk_metadata_requires_explicit_mode_and_identical_reference(self):
        from tests.test_monotonic_readers import fixture as sdk_fixture
        for mode in ('sdk', 'implicit-mode', 'foreign-child'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                parent = Path(directory)
                root, seed = parent / 'batch', parent / 'sdk'
                fixture(root)
                sdk_fixture(seed)
                reference = json.loads((seed / 'producer-reference.json').read_text())
                (root / 'producer-reference.json').write_text(json.dumps(reference))
                for child in (root / 'runs').iterdir():
                    (child / 'producer-reference.json').write_text(json.dumps(reference))
                if mode == 'foreign-child':
                    foreign = dict(reference, sha256='f' * 64)
                    (next((root / 'runs').iterdir()) / 'producer-reference.json').write_text(json.dumps(foreign))
                receipt = json.loads((root / 'execution-receipt.json').read_text())
                receipt.update(kind='functional_monotonic_batch_execution', clock_source='k6_go_monotonic_spike_v1', failure_reason=None)
                receipt['artifact_sha256']['producer-reference.json'] = digest(root / 'producer-reference.json')
                (root / 'execution-receipt.json').write_text(json.dumps(receipt))
                with patch('tests.batch_check.check_monotonic_run') as sdk_check:
                    if mode == 'sdk':
                        check(root, monotonic=True)
                        self.assertEqual(sdk_check.call_count, 2)
                    else:
                        with self.assertRaises(AssertionError):
                            check(root, monotonic=mode != 'implicit-mode')

    def test_missing_summary_rejected(self):
        self.probe(lambda schedule, ledger: ledger.pop(), should_fail=True)

    def test_missing_scheduled_job_rejected(self):
        def mutate(schedule, ledger):
            schedule['blocks'][0]['functional_runs'].append(deepcopy(schedule['blocks'][0]['functional_runs'][0]))
            schedule['runs'] = 3
            ledger.pop()
        self.probe(mutate, should_fail=True)

    def test_retained_config_linked_to_assignment(self):
        self.probe(run_mutation=lambda root: (root / 'resolved-config.json').write_text('{"fixture":"foreign"}', 'utf-8'), should_fail=True)

    def test_retained_plan_linked_to_assignment(self):
        self.probe(run_mutation=lambda root: (root / 'load-plan.json').write_text('{"run_id":"foreign"}', 'utf-8'), should_fail=True)

    def test_mapped_posix_root_is_explicit_and_rejects_foreign_identity(self):
        def mutate(schedule, ledger):
            for row in ledger:
                if row['phase'] == 'assigned':
                    a = row['assignment']
                    a['directory'] = '/recorded/batch/runs/' + a['run_id']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root, mutate)
            with patch('tests.batch_check.check_run'):
                check(root, recorded_root='/recorded/batch')
                with self.assertRaises(AssertionError):
                    check(root, recorded_root='/foreign/batch')
