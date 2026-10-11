"""Audit a real killed replica fixture; missing physical tail stays unknown."""
import argparse
from pathlib import Path

from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import load_document, require, validate_document


def check(directory):
    report = load_document((directory / 'report.json').read_text('utf-8'))
    require(report['schema_version'] == 1 and report['protocol_version'] == 2
            and report['kind'] == 'synthetic_forced_kill', 'wrong fixture report')
    require(report['execution_observed'] and report['forced_termination_verified'], 'no active physical kill evidence')
    require(report['research_results'] is False and report['physical_complete'] is False
            and report['h1_eligible'] is False and report['h2_eligible'] is False, 'fixture claims research eligibility')
    physical = [load_document(line) for line in (directory / 'replica.stdout').read_text('utf-8').splitlines()]
    audit = audit_replica_stream(physical, report['run_id'], report['replica_id'])
    require(len(audit['boots']) == 1 and not audit['physical_complete'], 'kill certified complete raw')
    boot = audit['boots'][0]
    require(boot['boot_id'] == report['boot_id'] and boot['reasons'] == ['missing_shutdown']
            and boot['terminal_events_observed'] == 0 and boot['tail_loss_count'] is None
            and boot['missing_terminal_count'] is None, 'unknown killed tail was fabricated')
    logical = [validate_document('router-event', load_document(line))
               for line in (directory / 'router.jsonl').read_text('utf-8').splitlines()]
    require(len(logical) == report['router_terminals'] == 1 and report['router_inflight'] == 0, 'lost logical terminal')
    terminal = logical[0]
    require(terminal['run_id'] == report['run_id'] and terminal['request_id'] == report['request_id']
            and terminal['replica_id'] == report['replica_id'] and terminal['attempted'] is True
            and terminal['outcome'] == 'transport_error', 'kill lost or recategorized router error')
    wire = validate_document('error-response', load_document((directory / 'client-response.json').read_text('utf-8')))
    require(report['client_status'] == 502 and wire['request_id'] == report['request_id']
            and wire['replica_id'] == report['replica_id'] and wire['error_code'] == 'transport_error', 'kill lost client error')
    return audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    check(args.input)
    print('Real forced kill: client/router error preserved; physical tail unknown, research ineligible')


if __name__ == '__main__':
    main()
