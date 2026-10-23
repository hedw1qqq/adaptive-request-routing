"""Independent functional audit of explicit SDK coordinator runs, not a scientific seal."""
import argparse
import hashlib
import math
import subprocess
from pathlib import Path

from scripts.artifact_retention import inventory
from scripts.monotonic_direct import CLOCK_SOURCE, parse_stream
from scripts.validate_contracts import load_document, require, validate_document
from scripts.verify_run import RunReader, expected_work_class, reconcile_events, verify_configuration, verify_timeline, verify_run
from tests.monotonic_native_check import check_reference

SCRIPTS = frozenset(('core.mjs', 'workload.mjs', 'monotonic-core.mjs',
                     'monotonic-bound-core.mjs', 'monotonic-bound-workload.mjs'))


def snapshot(root):
    return inventory(root, max_files=256, max_bytes=128 << 20)


def check(root, *, compose=False, interrupted=False, faults=False,
          reference_root=None, verify_daemon=False):
    root = Path(root)
    before = snapshot(root)
    proof = load_document((root / 'execution-receipt.json').read_text('utf-8'))
    validate_document('compose-monotonic-execution' if compose else 'native-monotonic-execution', proof)
    require(proof['clock_source'] == CLOCK_SOURCE, 'wrong source')
    require(proof['status'] == ('aborted' if interrupted else 'completed'), 'wrong execution outcome')
    require(proof['artifact_io_success'], 'artifact IO failed')
    for key in ('research_results', 'h1_eligible', 'h2_eligible', 'physical_complete',
                'resource_verified', 'measurement_completion_verified'):
        require(proof[key] is False, 'functional receipt certified '+key)
    reader = RunReader(root, proof['artifact_sha256'], 200000)
    for name, digest in proof['artifact_sha256'].items():
        require(Path(name).name == name and '/' not in name and '\\' not in name, 'unsafe payload')
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, 'payload hash mismatch: '+name)
    config, plan = reader.document('resolved-config.json', 'config'), reader.document('load-plan.json', 'load-plan')
    _, _, start, end = verify_configuration(reader, proof, check_input_copies=False)
    if compose:
        for name, expected in [('resolved-config.json', config), ('load-plan.json', plan)]:
            require(load_document((root / 'input' / name).read_text('utf-8')) == expected, 'input/config copy mismatch')
    check_reference(reader.document('producer-reference.json'), reference_root)
    source = reader.document('producer-monotonic-anchor.json', 'producer-monotonic-bound-anchor')
    binding = reader.document('producer-monotonic-binding.json', 'producer-monotonic-binding')
    require(binding['producer'] == source and source['run_id'] == proof['run_id'], 'source binding mismatch')
    require(binding['estimated_measurement_origin_utc'] == proof['estimated_measurement_origin_utc'], 'wrong phase origin')
    require(binding['clock_error_bound_ns'] is None and not binding['h1_eligible'] and not binding['h2_eligible'], 'false precision claim')
    require('producer-binding.json' not in proof['artifact_sha256'] and
            'producer-anchor.json' not in proof['artifact_sha256'], 'mixed clock modes')
    if interrupted and 'client-events.jsonl' not in proof['artifact_sha256']:
        require(proof['client_events'] == 0 and not (root / 'client-events.jsonl').exists(), 'unhashed client stream')
        clients = []
    else:
        clients = reader.rows('client-events.jsonl', 'client-event')
    require(len(clients) == proof['client_events'] and len({r['request_id'] for r in clients}) == len(clients), 'client closure mismatch')
    for row in clients:
        require(row['run_id'] == proof['run_id'] and row['request_id'] == f"{proof['run_id']}:{row['work_index']}" and
                row['work_class'] == expected_work_class(plan['workload_seed'], row['work_index'], plan['long_fraction']), 'work identity mismatch')
    timeline = reader.rows('timeline.jsonl', 'timeline')
    require(all(row['run_id'] == proof['run_id'] for row in timeline), 'foreign timeline')
    control = verify_timeline(reader, config, proof['run_id'], start, end)
    require(control['status'] == ('fail' if interrupted else 'pass'), 'control/config mismatch')
    boots = reader.rows('boot-observations.jsonl', 'replica-lifecycle')
    ids = {e['id'] for e in config['replicas']['endpoints']}
    require(len(boots) == len(ids) and {b['replica_id'] for b in boots} == ids and
            all(b['run_id'] == proof['run_id'] and b['phase'] == 'boot' for b in boots), 'boot identity/coverage mismatch')
    arrival = None
    if interrupted:
        require(proof['failure_reason'] == 'parent_canceled', 'missing cancellation reason')
        require(any(not row['attempted'] and row['sent_utc'] is None for row in timeline), 'canceled event fabricated/lost')
    else:
        parsed, summary, observed_source = parse_stream(reader.bytes('k6.stdout'), bound=True)
        require(parsed == clients and observed_source == source and
                summary == reader.document('generator-summary.json', 'monotonic-generator-summary'), 'raw stream mismatch')
        require(summary['actual'] == summary['terminal'] == len(clients), 'summary count mismatch')
        area, rate = 0., plan['start_rate_rps']
        for stage in plan['stages']:
            area += (rate+stage['target_rate_rps'])*.5*stage['duration_ms']/1000
            rate = stage['target_rate_rps']
        require(summary['planned'] == math.floor(area) and summary['iterations'] == len(clients) and
                (summary['preallocated_vus'], summary['max_vus']) == (plan['preallocated_vus'], plan['max_vus']), 'arrival/config mismatch')
        gap = summary['planned']-summary['actual']-summary['dropped_iterations']
        arrival = dict(planned=summary['planned'], actual=summary['actual'], dropped=summary['dropped_iterations'], gap=gap,
                       quality='pass' if summary['dropped_iterations'] == 0 and abs(gap) <= 1 else 'fail')
        require(all(row['outcome'] == 'applied' for row in timeline), 'failed control event')
    reconciliation = None
    if compose:
        require(proof['cleanup_verified'] and proof['settings_requests_verified'] and proof['readiness_verified'] and
                proof['source_verified'] is False, 'owned execution gates mismatch')
        ownership = reader.rows('ownership.jsonl')
        require(ownership[0]['phase'] == 'creation_intent' and ownership[-1]['phase'] == 'removed' and
                ownership[-1]['cleanup_verified'] and ownership[-1]['container_ids'] == ownership[-1]['network_ids'] == {}, 'cleanup ledger incomplete')
        created = [r for r in ownership if r['phase'] == 'created']
        require(len(created) == 1 and created[0]['creation_verified'], 'creation identity missing')
        spec = reader.document('compose.json')
        require(set(created[0]['container_ids']) == set(spec['services']) and
                set(created[0]['network_ids']) == {'clock', 'control', 'data'}, 'owned resource set mismatch')
        require(all(row['context'] == ownership[0]['context'] and row['daemon_id'] == ownership[0]['daemon_id'] for row in ownership), 'ownership changed daemon')
        generator = spec['services']['generator']
        reference = reader.document('producer-reference.json')
        require(generator['entrypoint'] == ['/arr-k6'] and generator['command'][-1] == '/work/load/monotonic-bound-workload.mjs' and
                generator['environment']['ARR_MONOTONIC_BOUND'] == '1' and
                generator['environment']['ARR_CLOCK_ENDPOINT'] == 'http://clock-relay:9082/clock/v1/monotonic-probe', 'wrong generator mode')
        mounts = [m for m in generator['volumes'] if m['target'] == '/arr-k6']
        require(len(mounts) == 1 and mounts[0] == dict(type='bind', source=reference['path'], target='/arr-k6', read_only=True), 'SDK mount mismatch')
        settings = reader.document('settings.json')
        require({r['service'] for r in settings} == set(spec['services']), 'settings identity missing')
        for row in settings:
            want = spec['services'][row['service']]
            require(row['container_id'] == created[0]['container_ids'][row['service']] and
                    all(row[key] == want[field] for key, field in [('cpu_set', 'cpuset'), ('memory_bytes', 'mem_limit'),
                        ('pids_limit', 'pids_limit'), ('user', 'user'), ('read_only', 'read_only')]), 'settings mismatch')
            for key in ('entrypoint', 'command'):
                if key in want: require(row[key] == want[key], 'wrong inspected '+key)
        snapshots = [reader.document('generator-source-'+phase+'.json') for phase in ('before', 'after')]
        require(snapshots[0]['files'] == snapshots[1]['files'] and set(snapshots[0]['files']) == SCRIPTS and
                [(v['phase'], v['status']) for v in snapshots] == [('before', 'captured'), ('after', 'unchanged')], 'script closure changed')
        for name, identity in snapshots[0]['files'].items():
            raw = reader.bytes('generator-'+name)
            require(identity == dict(payload='generator-'+name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()) and
                    (root / 'input/load' / name).read_bytes() == raw, 'captured script mismatch')
        physical = {e['id']: reader.rows(e['id']+'.stdout') for e in config['replicas']['endpoints']}
        reconciliation = reconcile_events(clients, reader.rows('router.stdout'), physical, run_id=proof['run_id'])
        require(reconciliation['reconciliation']['status'] != 'fail', 'event reconciliation failed')
        if not interrupted and not faults:
            require(reconciliation['reconciliation']['status'] == 'pass' and reconciliation['physical']['status'] == 'pass', 'missing terminal/boot closure')
        if faults:
            require([r['action'] for r in timeline if r['phase'] == 'measurement'] == ['state', 'state', 'stop', 'start'] and
                    len(reconciliation['replicas']['replica-4']['boots']) == 2, 'missing fault/restart evidence')
        if verify_daemon:
            base = ['docker', '--context', ownership[0]['context']]
            def command(args):
                return subprocess.run(base+args, check=True, capture_output=True, timeout=15).stdout.decode('utf-8').strip()
            require(load_document(command(['info', '--format', '{{json .ID}}'])) == ownership[0]['daemon_id'], 'different live daemon')
            selector = 'label=com.docker.compose.project='+proof['project']
            require(not command(['ps', '-aq', '--no-trunc', '--filter', selector]) and
                    not command(['network', 'ls', '-q', '--no-trunc', '--filter', selector]), 'owned resources remain')
    report = verify_run(root)
    for name in ('integrity', 'configuration', 'clock_binding'):
        require(report['gates'][name]['status'] == 'pass', 'general verifier rejected '+name)
    require(report['gates']['execution']['status'] == ('fail' if interrupted else 'pass'), 'general execution mismatch')
    if arrival:
        require(report['gates']['generator']['status'] == arrival['quality'], 'general arrival quality mismatch')
    require(report['gates']['source']['status'] == report['gates']['precision']['status'] == 'unknown' and
            not report['h1_eligible'] and not report['h2_eligible'], 'general verifier promoted scientific gates')
    require(snapshot(root) == before, 'audit modified raw')
    print(root.name+': '+str(len(clients))+' SDK client records, '+str(len(proof['artifact_sha256']))+
          ' payload hashes; '+proof['status']+'; functional evidence only')
    if arrival: print('  arrivals='+str(arrival))
    if reconciliation:
        print('  events='+reconciliation['reconciliation']['status']+', boot closure='+reconciliation['physical']['status']+
              ', counts='+str(reconciliation['counts'])+', reasons='+str(reconciliation['reconciliation']['reasons']))
    return reconciliation


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--compose', action='store_true')
    p.add_argument('--interrupted', action='store_true')
    p.add_argument('--faults', action='store_true')
    p.add_argument('--verify-daemon', action='store_true')
    p.add_argument('--reference-root', type=Path)
    args = p.parse_args()
    check(args.input, compose=args.compose, interrupted=args.interrupted, faults=args.faults,
          reference_root=args.reference_root, verify_daemon=args.verify_daemon)
