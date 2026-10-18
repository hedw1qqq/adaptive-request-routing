"""Check fresh native API/CLI artifacts independently, without scientific claims."""
import argparse
import hashlib
from pathlib import Path
from scripts.validate_contracts import load_document, require, validate_document
from scripts.compose_functional import parse_generator_output
from scripts.artifact_retention import inventory
from scripts.verify_run import verify_run


def verify_general(directory, *, canceled=False):
    before = inventory(directory)
    report = verify_run(directory)
    require(inventory(directory) == before, 'general verifier changed native raw')
    require(report.get('receipt_kind') == 'native_functional_execution', 'general native receipt dispatch failed')
    for name in ('integrity', 'configuration', 'clock_binding'):
        require(report['gates'][name]['status'] == 'pass', 'general native '+name+' failed')
    require(report['gates']['execution']['status'] == ('fail' if canceled else 'pass'), 'general native status mismatch')
    if not canceled:
        for name in ('generator', 'timeline'):
            require(report['gates'][name]['status'] == 'pass', 'general native '+name+' failed')
        require(report['observations']['native_clients']['terminal_count'] > 50, 'native general terminal count missing')
    for name in ('events', 'physical', 'source', 'runtime', 'resources', 'resource_coverage', 'precision', 'measurement_completion'):
        require(report['gates'][name]['status'] == 'unknown', 'native incorrectly certified '+name)
    require(not report['h1_eligible'] and not report['h2_eligible'], 'general native science fabrication')
    return report


def verify(directory):
    receipt = validate_document('native-execution', load_document((directory / 'execution-receipt.json').read_text('utf-8')))
    require(receipt['status'] == 'completed' and receipt['artifact_io_success'], 'native execution failed')
    require(not any(receipt[key] for key in ('research_results', 'h1_eligible', 'h2_eligible', 'physical_complete', 'resource_verified', 'measurement_completion_verified')),
            'native receipt fabricated eligibility')
    for name, digest in receipt['artifact_sha256'].items():
        require(Path(name).name == name and '/' not in name and '\\' not in name, 'unsafe payload name')
        require(hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest, 'payload hash mismatch')
    require(len(receipt['artifact_sha256']) == 13, 'missing native payload')
    clients = [validate_document('client-event', load_document(line))
               for line in (directory / 'client-events.jsonl').read_text('utf-8').splitlines()]
    summary = validate_document('generator-summary', load_document((directory / 'generator-summary.json').read_text('utf-8')))
    raw_clients, raw_summary = parse_generator_output((directory / 'k6.stdout').read_bytes())
    require(clients == raw_clients and summary == raw_summary, 'stream differs from actual raw')
    require(len(clients) > 50 and len(clients) == receipt['client_events'] == summary['actual'] == summary['terminal'], 'client count mismatch')
    source = validate_document('producer-anchor', load_document((directory / 'producer-anchor.json').read_text('utf-8')))
    binding = validate_document('producer-binding', load_document((directory / 'producer-binding.json').read_text('utf-8')))
    require(binding['producer'] == source and receipt['estimated_measurement_origin_utc'] == binding['estimated_measurement_origin_utc'], 'wrong phase binding')
    timeline = [validate_document('timeline', load_document(line)) for line in (directory / 'timeline.jsonl').read_text('utf-8').splitlines()]
    boots = [validate_document('replica-lifecycle', load_document(line)) for line in (directory / 'boot-observations.jsonl').read_text('utf-8').splitlines()]
    require(len(boots) == 4 and len(timeline) == 5 and all(row['outcome'] == 'applied' for row in timeline), 'control/boot ledger mismatch')
    require(all(row['run_id'] == receipt['run_id'] for row in clients + timeline + boots), 'foreign raw record')
    validate_document('config', load_document((directory / 'resolved-config.json').read_text('utf-8')))
    validate_document('load-plan', load_document((directory / 'load-plan.json').read_text('utf-8')))
    verify_general(directory)
    print(f'{directory.name}: {len(clients)} actual client events, 13 payload hashes, 5 control rows; no scientific seal')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    directory = parser.parse_args().input
    for name in ('native-api', 'native-cli'):
        verify(directory / name)
    canceled = directory / 'native-cli-cancel'
    receipt = validate_document('native-execution', load_document((canceled / 'execution-receipt.json').read_text('utf-8')))
    require(receipt['status'] == 'aborted' and receipt['failure_reason'] == 'parent_canceled' and receipt['artifact_io_success'], 'SIGINT receipt mismatch')
    for name, digest in receipt['artifact_sha256'].items():
        require(Path(name).name == name and '/' not in name and '\\' not in name, 'unsafe canceled payload name')
        require(hashlib.sha256((canceled / name).read_bytes()).hexdigest() == digest, 'canceled payload hash mismatch')
    timeline = [validate_document('timeline', load_document(line)) for line in (canceled / 'timeline.jsonl').read_text('utf-8').splitlines()]
    require(len(timeline) == 5 and not timeline[-1]['attempted'] and timeline[-1]['sent_utc'] is None, 'canceled planned event lost/fabricated')
    verify_general(canceled, canceled=True)
    print('native-cli-cancel: SIGINT aborted, partial payload hashes and not-attempted event verified')


if __name__ == '__main__':
    main()
