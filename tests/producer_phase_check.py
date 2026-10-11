"""Check actual k6 source -> owned binding -> measurement fault fixture."""
import argparse
from pathlib import Path
from scripts.validate_contracts import load_document, require, validate_document
from scripts.compose_functional import parse_generator_output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    directory = parser.parse_args().input
    source = validate_document('producer-anchor', load_document((directory / 'phase-live-producer-anchor.json').read_text('utf-8')))
    binding = validate_document('producer-binding', load_document((directory / 'phase-live-producer-binding.json').read_text('utf-8')))
    rows = [validate_document('timeline', load_document(line))
            for line in (directory / 'producer-phase-live.jsonl').read_text('utf-8').splitlines()]
    require(binding['producer'] == source and binding['warmup_ns'] == 1_000_000_000, 'wrong actual phase binding')
    require(binding['clock_error_bound_ns'] is None and binding['h1_eligible'] is False and binding['h2_eligible'] is False, 'barrier certified accuracy')
    require(len(rows) == 5 and all(row['run_id'] == source['run_id'] and row['outcome'] == 'applied' for row in rows), 'incomplete phase timeline')
    require([row['phase'] for row in rows] == ['initialization']*4 + ['measurement'], 'wrong phase order')
    fault = rows[-1]
    require(fault['origin_utc'] == binding['estimated_measurement_origin_utc']
            and fault['planned_offset_ns'] == 0 and fault['actual_lower_offset_ns'] >= 0
            and fault['anchor_uncertainty_ns'] is None, 'phase origin/bounds mismatch')
    clients = [validate_document('client-event', load_document(line))
               for line in (directory / 'phase-live-client.jsonl').read_text('utf-8').splitlines()]
    summary = validate_document('generator-summary', load_document((directory / 'phase-live-generator.summary').read_text('utf-8')))
    raw_clients, raw_summary = parse_generator_output((directory / 'phase-live-k6.stdout').read_bytes())
    require(clients == raw_clients and summary == raw_summary, 'stream recorder differs from actual k6 raw')
    require(len(clients) > 50 and summary['actual'] == summary['terminal'] == summary['iterations'] == len(clients),
            'producer terminal counter mismatch')
    require(all(client['run_id'] == source['run_id'] for client in clients) and summary['run_id'] == source['run_id'],
            'foreign producer output')
    print(f'Actual native producer: {len(clients)} client records, summary, binding and 5 control rows validated; accuracy unknown')


if __name__ == '__main__':
    main()
