"""Offline observed-run reconciliation. Scientific eligibility requires separate gates."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
from urllib.parse import urlsplit

from scripts.artifact_retention import source_file, load_document, inventory, safe_path, index_bytes
from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import require, validate_document
from scripts.generator_input_observation import audit_generator_inputs
from scripts.source_options import validate_evidence, add_sdk_arguments, attach_sdk

MAX_EVENTS = 200000
MAX_LINE_BYTES = 1 << 20
NATIVE_PAYLOADS = frozenset(('resolution.json', 'resolved-config.json', 'load-plan.json', 'admin-targets.json',
    'k6-config.json', 'boot-observations.jsonl', 'timeline.jsonl', 'producer-binding.json', 'k6.stdout',
    'k6.stderr', 'client-events.jsonl', 'producer-anchor.json', 'generator-summary.json'))
MONOTONIC_SOURCE = 'k6_go_monotonic_spike_v1'
MONOTONIC_NATIVE_PAYLOADS = (NATIVE_PAYLOADS - {'producer-anchor.json', 'producer-binding.json'}) | {
    'producer-monotonic-anchor.json', 'producer-monotonic-binding.json', 'producer-reference.json'}
RECEIPT_SCHEMAS = dict(native_functional_execution='native-execution',
    owned_compose_functional_execution='compose-execution', native_monotonic_functional_execution='native-monotonic-execution',
    owned_compose_monotonic_functional_execution='compose-monotonic-execution')


def monotonic_receipt(receipt):
    kind = receipt.get('kind')
    require(kind in RECEIPT_SCHEMAS, 'unsupported execution kind')
    mono = kind in ('native_monotonic_functional_execution', 'owned_compose_monotonic_functional_execution')
    require(receipt.get('clock_source') == MONOTONIC_SOURCE if mono else 'clock_source' not in receipt, 'receipt clock source mismatch')
    return mono


def parse_document(text):
    depth, quoted, escaped = 0, False, False
    for char in text:
        if quoted:
            if escaped: escaped = False
            elif char == '\\': escaped = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char in '[{':
            depth += 1
            require(depth <= 128, 'JSON nesting bound exceeded')
        elif char in ']}': depth -= 1
    try: return load_document(text)
    except RecursionError as error: raise ValueError('JSON nesting bound exceeded') from error


def expected_work_class(seed, index, fraction):
    mask = (1 << 64)-1
    def mix(value):
        value = (value + 0x9e3779b97f4a7c15) & mask
        value = ((value ^ (value >> 30)) * 0xbf58476d1ce4e5b9) & mask
        value = ((value ^ (value >> 27)) * 0x94d049bb133111eb) & mask
        return value ^ (value >> 31)
    uniform = (mix((int(seed) + mix(index)) & mask) >> 11) / 9007199254740992
    return 'long' if uniform < fraction else 'short'


def gate(status, *reasons):
    return dict(status=status, reasons=list(reasons))


def bounded_rows(path, *, max_events=MAX_EVENTS, max_line_bytes=MAX_LINE_BYTES):
    require(type(max_events) is int and 1 <= max_events <= 10000000, 'invalid event bound')
    require(type(max_line_bytes) is int and 1 <= max_line_bytes <= MAX_LINE_BYTES, 'invalid line bound')
    with source_file(Path(path)) as source:
        count = 0
        while line := source.readline(max_line_bytes + 1):
            count += 1
            require(count <= max_events, 'event bound exceeded')
            require(len(line) <= max_line_bytes and line.endswith(b'\n'), 'oversized/unterminated JSONL')
            yield parse_document(line.decode('utf-8'))


def event_index(rows, schema, run_id):
    result = {}
    for row in rows:
        validate_document(schema, row)
        require(row['run_id'] == run_id, 'foreign run record')
        key = row['request_id']
        require(key not in result, 'duplicate request terminal')
        result[key] = row
    return result


def difference(keys):
    # Complete sets remain reconstructible from immutable raw; sample is bounded.
    return dict(count=len(keys), sample=sorted(keys)[:32])


def reconcile_events(clients, routers, physical, *, run_id):
    c = event_index(clients, 'client-event', run_id)
    r = event_index(routers, 'router-event', run_id)
    require(len({row['work_index'] for row in c.values()}) == len(c), 'duplicate work index')
    tokens, p, reports = set(), {}, {}
    for replica, rows in physical.items():
        reports[replica] = audit_replica_stream(rows, run_id, replica)
        for row in rows:
            if row.get('kind') == 'replica_lifecycle': continue
            require(row['request_id'] not in p, 'multiple physical attempts for request')
            p[row['request_id']] = row
    for row in r.values():
        reserved = row['token_id'] is not None
        require(reserved == (row['selected_reason'] != 'reject'), 'reservation/rejection mismatch')
        require(not row['attempted'] or reserved, 'attempt without reservation')
        if reserved:
            require(row['token_id'] not in tokens, 'duplicate reservation token')
            tokens.add(row['token_id'])
            require(row['replica_id'] in physical and row['epoch'] is not None and
                    row['reserve_offset_ns'] is not None and row['reserve_offset_ns'] <= row['terminal_offset_ns'],
                    'invalid reserved terminal')
    for key in r.keys() & p.keys():
        require(r[key]['attempted'] and r[key]['replica_id'] == p[key]['replica_id'], 'physical/router attempt mismatch')
    for key in c.keys() & r.keys():
        if c[key]['outcome'] == 'success':
            require(r[key]['outcome'] == 'success' and c[key]['replica_id'] == r[key]['replica_id'], 'successful client/router mismatch')
    for key in c.keys() & p.keys():
        require(c[key]['work_class'] == p[key]['work_class'], 'client/physical work class mismatch')
    for key in r.keys() & p.keys():
        if r[key]['outcome'] == 'success':
            require(p[key]['outcome'] == 'success', 'successful router/physical mismatch')
    attempted = {key for key, row in r.items() if row['attempted']}
    successful = {key for key, row in r.items() if row['outcome'] == 'success'}
    client_success = {key for key, row in c.items() if row['outcome'] == 'success'}
    differences = dict(client_without_router=difference(c.keys() - r.keys()),
                       router_without_client=difference(r.keys() - c.keys()),
                       physical_without_attempted_router=difference(p.keys() - attempted),
                       attempted_router_without_physical=difference(attempted - p.keys()),
                       successful_router_without_physical=difference(successful - p.keys()),
                       successful_client_without_router=difference(client_success - r.keys()))
    reasons = [key for key, value in differences.items() if value['count']]
    failed = bool(differences['physical_without_attempted_router']['count'] or
                  differences['successful_router_without_physical']['count'] or
                  differences['successful_client_without_router']['count'])
    known_loss = any(b['known_sequence_gap_count'] or b['missing_terminal_count'] or b['dropped'] or b['write_errors']
                     for report in reports.values() for b in report['boots'])
    physical_status = 'fail' if known_loss else 'pass' if reports and all(v['physical_complete'] for v in reports.values()) else 'unknown'
    return dict(schema_version=1, protocol_version=2, kind='observed_event_reconciliation', run_id=run_id,
                research_results=False, h1_eligible=False, h2_eligible=False,
                counts=dict(clients=len(c), routers=len(r), reservations=len(tokens), attempts=len(attempted),
                            physical_terminals=len(p), successful_clients=len(client_success)),
                differences=differences, replicas=reports,
                reconciliation=gate('fail' if failed else 'unknown' if reasons else 'pass', *reasons),
                physical=gate(physical_status, *([] if physical_status == 'pass' else ['incomplete_physical_boots'])))


class RunReader:
    def __init__(self, root, hashes, max_events):
        self.root, self.hashes, self.max_events = root, hashes, max_events
        self.events = 0

    def bytes(self, name):
        safe_path(name)
        require(name in self.hashes, 'unhashed required document')
        with source_file(self.root / name) as source:
            raw = source.read(MAX_LINE_BYTES + 1)
        require(len(raw) <= MAX_LINE_BYTES and hashlib.sha256(raw).hexdigest() == self.hashes[name], 'document bound/hash mismatch')
        return raw

    def document(self, name, schema=None):
        raw = self.bytes(name)
        value = parse_document(raw.decode('utf-8'))
        if schema: validate_document(schema, value)
        return value

    def lines(self, name):
        safe_path(name)
        require(name in self.hashes, 'unhashed required stream')
        digest = hashlib.sha256()
        with source_file(self.root / name) as source:
            while line := source.readline(MAX_LINE_BYTES + 1):
                self.events += 1
                require(self.events <= self.max_events, 'aggregate record budget exceeded')
                require(len(line) <= MAX_LINE_BYTES and line.endswith(b'\n'), 'stream line exceeds bound/is unterminated')
                digest.update(line)
                yield line.decode('utf-8').removesuffix('\n').removesuffix('\r')
        require(digest.hexdigest() == self.hashes[name], 'stream hash changed')

    def rows(self, name, schema=None):
        values = []
        for line in self.lines(name):
            value = parse_document(line)
            if schema: validate_document(schema, value)
            values.append(value)
        return values


def verify_configuration(reader, receipt, *, check_input_copies=True):
    c = reader.document('resolved-config.json', 'config')
    load = reader.document('load-plan.json', 'load-plan')
    resolution = reader.document('resolution.json')
    if 'job' in resolution: validate_document('job-resolution', resolution)
    else:
        require(set(resolution) == {'schema_version', 'protocol_version', 'kind', 'research_results', 'config',
                                   'load_plan', 'measurement_start_offset_ms', 'measurement_end_offset_ms'} and
                resolution['schema_version'] == 1 and resolution['protocol_version'] == 2 and
                resolution['kind'] == 'protocol2_load_resolution' and resolution['research_results'] is False,
                'unsupported load resolution')
    require(resolution['config'] == c and resolution['load_plan'] == load, 'resolution/config/load mismatch')
    start, end = resolution['measurement_start_offset_ms'], resolution['measurement_end_offset_ms']
    require(type(start) is int and type(end) is int and 0 <= start < end, 'invalid phase bounds')
    require(load['run_id'] == receipt['run_id'] and load['workload_seed'] == str(c['seeds']['workload']) and
            load['profile'] == c['workload']['profile'] and load['response_bytes'] == c['workload']['response_bytes'] and
            load['long_fraction'] == c['workload']['long_fraction'] and
            load['client_deadline_ms'] == c['deadlines']['client_ms'] and
            (load['preallocated_vus'], load['max_vus']) == (c['arrivals']['preallocated_vus'], c['arrivals']['max_vus']),
            'load/config binding mismatch')
    require(end - start == receipt['measurement_duration_ms'] == sum(s['duration_s'] for s in c['arrivals']['stages']) * 1000 and
            end == sum(s['duration_ms'] for s in load['stages']), 'phase duration mismatch')
    require(start % 1000 == 0 and start <= 86400000 and load['graceful_stop_ms'] % 1000 == 0 and
            load['index_offset'] == 0, 'noncanonical resolution phases/index')
    rate = initial_rate = c['arrivals']['start_rate_rps']
    stages = []
    if start:
        initial_rate = math.floor(.3*c['arrivals']['reference_capacity_rps'] + .5)
        connection = min(30000, start)
        stages.append(dict(duration_ms=connection, target_rate_rps=initial_rate))
        if initial_rate != rate: stages.append(dict(duration_ms=0, target_rate_rps=rate))
        if start > connection: stages.append(dict(duration_ms=start-connection, target_rate_rps=rate))
    for stage in c['arrivals']['stages']:
        target = stage['rate_rps']
        if stage.get('transition', 'hold') == 'hold' and target != rate:
            stages.append(dict(duration_ms=0, target_rate_rps=target))
        stages.append(dict(duration_ms=int(stage['duration_s']*1000), target_rate_rps=target))
        rate = target
    require(load['start_rate_rps'] == initial_rate and load['stages'] == stages, 'load differs from ResolveLoad projection')
    for name, expected in [('input/resolved-config.json', c), ('input/load-plan.json', load)]:
        if check_input_copies and (reader.root / name).exists():
            # Input copies are covered by the complete inventory, even when absent
            # from the flat runner receipt's payload map.
            require(reader.document(name) == expected, 'input/config copy mismatch')
    return c, load, start, end


def verify_generator(reader, clients, load, run_id, *, clock_source=None):
    require(clock_source in (None, MONOTONIC_SOURCE), 'unknown generator clock source')
    mono = clock_source is not None
    anchor_prefix = 'ARR_MONO_BOUND_ANCHOR ' if mono else 'ARR_ANCHOR '
    summary_prefix = 'ARR_MONO_SUMMARY ' if mono else 'ARR_SUMMARY '
    summary_schema = 'monotonic-generator-summary' if mono else 'generator-summary'
    raw_clients, summaries, anchors = [], [], []
    for line in reader.lines('k6.stdout'):
        message = line.strip()
        if message.startswith('{'):
            value = parse_document(message)
            require(isinstance(value, dict) and isinstance(value.get('msg'), str) and
                    isinstance(value.get('level'), str) and value['level'] not in ('error', 'fatal', 'panic'),
                    'generator observation error')
            message = value['msg']
        markers = {anchor_prefix: 'producer-monotonic-bound-anchor' if mono else 'producer-anchor',
                   'ARR_EVENT ': 'client-event', summary_prefix: summary_schema}
        prefix = next((p for p in markers if message.startswith(p)), None)
        if prefix is None:
            require(not message.startswith('ARR_'), 'unknown producer marker')
            continue
        require(not summaries, 'producer observations after summary')
        value = parse_document(message[len(prefix):])
        validate_document(markers[prefix], value)
        require(value['run_id'] == run_id, 'foreign raw producer record')
        if prefix == anchor_prefix:
            require(not anchors and not raw_clients, 'duplicate/late anchor')
            anchors.append(value)
        elif prefix == 'ARR_EVENT ':
            require(anchors, 'client before producer anchor')
            index = value['work_index']
            require(index >= load['index_offset'] and value['request_id'] == f'{run_id}:{index}' and
                    value['work_class'] == expected_work_class(load['workload_seed'], index, load['long_fraction']),
                    'producer workload identity mismatch')
            raw_clients.append(value)
        else:
            require(anchors, 'summary without producer anchor')
            if mono:
                require(all(value[k] == anchors[0][k] for k in ('run_id', 'epoch_id', 'clock_source', 'clock_module', 'go_version')),
                        'monotonic summary source mismatch')
            else:
                require(value['k6_version'] == '2.3.0', 'summary without pinned producer')
            summaries.append(value)
    require(raw_clients == clients, 'raw/parsed client mismatch')
    require(len(summaries) <= 1 and len(anchors) <= 1, 'duplicate producer summary/anchor')
    if not summaries:
        require('generator-summary.json' not in reader.hashes, 'saved summary absent in raw')
        return gate('unknown', 'missing_generator_summary'), dict(planned=None, actual=None, dropped=None, gap=None), anchors
    summary = reader.document('generator-summary.json', summary_schema)
    require(summary == summaries[0] and summary['run_id'] == run_id, 'raw/parsed summary mismatch')
    require(summary['preallocated_vus'] == load['preallocated_vus'] and summary['max_vus'] == load['max_vus'], 'summary VU binding mismatch')
    area, rate = 0., load['start_rate_rps']
    for stage in load['stages']:
        area += (rate + stage['target_rate_rps']) * .5 * stage['duration_ms'] / 1000
        rate = stage['target_rate_rps']
    require(summary['planned'] == math.floor(area), 'summary planned count mismatch')
    require(summary['actual'] == summary['terminal'] == summary['iterations'] == len(clients), 'generator terminal count mismatch')
    gap = summary['planned'] - summary['actual'] - summary['dropped_iterations']
    counts = dict(planned=summary['planned'], actual=summary['actual'], dropped=summary['dropped_iterations'], gap=gap)
    return gate('pass' if abs(gap) <= 1 and summary['dropped_iterations'] == 0 else 'fail',
                *([] if abs(gap) <= 1 and summary['dropped_iterations'] == 0 else ['arrival_accounting_or_drops'])), counts, anchors


def verify_timeline(reader, config, run_id, start, end):
    rows = reader.rows('timeline.jsonl', 'timeline')
    initial = config.get('initial_states', [dict(replica_id=e['id'], state=dict(service_multiplier=1, available=True, fail_probability=0))
                                           for e in config['replicas']['endpoints']])
    expected = {('initialization', f'init-state-{i}', s['replica_id']): ('state', 0, s['state']) for i, s in enumerate(initial)}
    for event in config['events']:
        for target in event['replica_ids']:
            expected[('measurement', event['event_id'], target)] = (event['type'], round(event['offset_s'] * 1e9), event['state'])
    observed, applied = set(), True
    for row in rows:
        require(row['run_id'] == run_id, 'foreign timeline')
        key = row['phase'], row['event_id'], row['target']
        require(key not in observed and key in expected, 'duplicate/foreign timeline target')
        observed.add(key)
        require((row['action'], row['planned_offset_ns'], row['state']) == expected[key], 'timeline/config mismatch')
        if row['phase'] == 'measurement': require(row['planned_offset_ns'] < (end-start)*1000000, 'timeline outside measurement')
        applied = applied and row['attempted'] and row['outcome'] == 'applied'
    require(observed == expected.keys(), 'missing planned timeline target')
    return gate('pass' if applied else 'fail', *([] if applied else ['control_not_applied']))


def read_receipt(reader):
    receipt = reader.document('execution-receipt.json')
    require(isinstance(receipt, dict), 'invalid execution receipt')
    kind = receipt.get('kind')
    mono = monotonic_receipt(receipt)
    validate_document(RECEIPT_SCHEMAS[kind], receipt)
    if mono:
        require('producer-reference.json' in receipt['artifact_sha256'], 'unbound SDK reference metadata')
        reader.document('producer-reference.json', 'producer-monotonic-reference')
    if kind.startswith('native_'):
        allowed = MONOTONIC_NATIVE_PAYLOADS if mono else NATIVE_PAYLOADS
        payloads = set(reader.hashes) - {'execution-receipt.json'}
        require(payloads == set(receipt['artifact_sha256']) and payloads <= allowed,
                'unlisted/unsupported native payload')
        required = allowed - ({'client-events.jsonl'} if receipt['client_events'] == 0 else set())
        require(receipt['status'] != 'completed' or required <= payloads, 'incomplete native execution payloads')
    return receipt


def verify_native_configuration(reader, receipt):
    c, load, start, end = verify_configuration(reader, receipt)
    require('job' not in reader.document('resolution.json') and all(e['type'] == 'state' for e in c['events']),
            'native resolution cannot own canonical job/process control')
    require(reader.document('k6-config.json') == {}, 'native k6 config differs from execution contract')
    targets = reader.document('admin-targets.json')
    ids, origins = set(), set()
    require(isinstance(targets, list) and len(targets) == c['replicas']['count'], 'native admin count mismatch')
    for target in targets:
        require(isinstance(target, dict) and set(target) == {'id', 'origin'} and isinstance(target['id'], str) and
                isinstance(target['origin'], str) and len(target['origin']) <= 2048, 'invalid native admin target')
        url = urlsplit(target['origin'])
        require(url.scheme == 'http' and url.hostname and url.username is None and url.password is None and
                url.path in ('', '/') and not url.query and not url.fragment and
                '?' not in target['origin'] and '#' not in target['origin'] and
                not any(char.isspace() or ord(char) < 32 for char in target['origin']), 'invalid native admin origin')
        port = url.port if url.port is not None else 80
        require(1 <= port <= 65535, 'invalid native admin port')
        origin = url.hostname.lower(), port
        require(target['id'] not in ids and origin not in origins, 'duplicate native admin identity/origin')
        ids.add(target['id']); origins.add(origin)
    require(ids == {e['id'] for e in c['replicas']['endpoints']}, 'native admin/config identity mismatch')
    return c, load, start, end


def verify_clock(reader, receipt, anchors, start):
    mono = monotonic_receipt(receipt)
    anchor = reader.document('producer-monotonic-anchor.json' if mono else 'producer-anchor.json',
                             'producer-monotonic-bound-anchor' if mono else 'producer-anchor')
    bound = reader.document('producer-monotonic-binding.json' if mono else 'producer-binding.json',
                            'producer-monotonic-binding' if mono else 'producer-binding')
    if mono:
        require('producer-anchor.json' not in reader.hashes and 'producer-binding.json' not in reader.hashes, 'mixed producer clock payloads')
    require(anchors == [anchor] and bound['producer'] == anchor and anchor['run_id'] == receipt['run_id'] and
            bound['warmup_ns'] == start*1000000 and
            receipt['estimated_measurement_origin_utc'] == bound['estimated_measurement_origin_utc'], 'producer binding mismatch')
    return gate('pass')


def verify_native(reader, receipt, binding, report, check):
    c, load, start, end = binding
    for name, reason in dict(events='native_without_router_raw', physical='native_without_physical_raw',
            source='native_source_binding_unsupported', environment='native_without_environment_capture',
            generator_input='native_without_generator_source_capture', app_runtime_collection='native_without_owned_runtime_capture',
            engine_collection='native_without_owned_engine_capture', runtime='native_without_owned_runtime_capture',
            resources='native_without_resource_capture', resource_coverage='native_without_resource_capture',
            precision='independent_precision_evidence_unavailable', measurement_completion='measurement_completion_unverified').items():
        report['gates'][name] = gate('unknown', reason)
    run_id = receipt['run_id']
    def clients():
        saved = 'client-events.jsonl' in reader.hashes
        require(saved or receipt['client_events'] == 0,
                'missing native client stream with declared terminals')
        values = reader.rows('client-events.jsonl', 'client-event') if saved else []
        event_index(values, 'client-event', run_id)
        require(len(values) == receipt['client_events'] and len({v['work_index'] for v in values}) == len(values),
                'native client count/index mismatch')
        require(all(v['replica_id'] is None or v['replica_id'] in {e['id'] for e in c['replicas']['endpoints']}
                    for v in values), 'native client/replica identity mismatch')
        cohort = [v for v in values if start*1000000 <= v['send_offset_ns'] < end*1000000]
        report['observations']['native_clients'] = dict(status='pass' if saved else 'unknown', terminal_count=len(values),
            stream_present=saved, reasons=[] if saved else ['not_created_before_first_terminal'],
            measurement_terminal_count=len(cohort), success_native_timing_missing=sum(v['outcome']=='success' and
            v['native_http_duration_ns'] is None for v in cohort))
        return values
    values = check('events', clients)
    if values is not None:
        report['gates']['events'] = gate('unknown', 'native_without_router_raw')
        result = check('generator', lambda: verify_generator(reader, values, load, run_id, clock_source=receipt.get('clock_source')))
        if result is not None:
            report['gates']['generator'], report['observations']['arrival_counts'], anchors = result
            check('clock_binding', lambda: verify_clock(reader, receipt, anchors, start))
    def control():
        boots = reader.rows('boot-observations.jsonl', 'replica-lifecycle')
        ids = {e['id'] for e in c['replicas']['endpoints']}
        require(len(boots) == len(ids) and {b['replica_id'] for b in boots} == ids and
                all(b['run_id'] == run_id and b['phase'] == 'boot' for b in boots), 'native boot identity/coverage mismatch')
        report['observations']['native_boots'] = dict(status='pass', count=len(boots), physical_complete=False)
        return verify_timeline(reader, c, run_id, start, end)
    check('timeline', control)


def verify_run(root, *, max_events=MAX_EVENTS, max_files=10000, max_bytes=1 << 30, source_evidence=None):
    require(type(max_events) is int and 1 <= max_events <= 10000000, 'invalid aggregate event bound')
    validate_evidence(source_evidence)
    root = Path(root).absolute()
    names = ('integrity', 'execution', 'configuration', 'events', 'generator', 'timeline', 'physical',
             'clock_binding', 'generator_input', 'app_runtime_collection', 'engine_collection', 'environment', 'source', 'runtime', 'resources', 'resource_coverage', 'precision', 'measurement_completion')
    report = dict(schema_version=1, protocol_version=2, kind='observed_run_verification', run_id=None,
                  research_results=False, h1_eligible=False, h2_eligible=False,
                  gates={name: gate('unknown', 'not_verified') for name in names}, observations={})
    def check(name, action):
        try:
            value = action()
            report['gates'][name] = value if isinstance(value, dict) and 'status' in value else gate('pass')
            return value
        except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError):
            report['gates'][name] = gate('fail', name + '_invalid')
            return None
    before = check('integrity', lambda: inventory(root, max_files=max_files, max_bytes=max_bytes))
    if before is None: return report
    report['input_inventory_sha256'] = hashlib.sha256(index_bytes(before)).hexdigest()
    report['input_files'], report['input_bytes'] = len(before['files']), before['total_bytes']
    def finish():
        report['events_read'] = reader.events
        # Every successful initial inventory has a final comparison, including
        # early schema/config failures. Source mutation never stays integrity pass.
        if check('integrity', lambda: inventory(root, max_files=max_files, max_bytes=max_bytes) == before) is False:
            report['gates']['integrity'] = gate('fail', 'source_changed_during_verification')
        if source_evidence is not None:
            if report['gates']['integrity']['status']!='pass': report['gates']['source']=gate('fail','base_integrity_invalid')
            elif report.get('clock_source') == MONOTONIC_SOURCE and 'sdk_evidence' not in source_evidence:
                report['gates']['source']=gate('unknown','monotonic_executable_source_binding_unsupported')
            elif report.get('receipt_kind') not in ('owned_compose_functional_execution','owned_compose_monotonic_functional_execution'):
                report['gates']['source']=gate('unknown', 'native_source_binding_unsupported' if
                    report.get('receipt_kind') in ('native_functional_execution','native_monotonic_functional_execution') else 'execution_scope_unverified')
            else:
                from scripts.source_binding import bind_source
                bound=bind_source(run_root=root,**source_evidence)
                require(bound['status']!='pass' or bound['run_inventory_sha256']==report['input_inventory_sha256'],'source binding inventory mismatch')
                report['observations']['source_binding']=bound
                report['gates']['source']=gate(bound['status'],*bound['reasons'])
        return report
    hashes = {e['path']: e['sha256'] for e in before['files']}
    reader = RunReader(root, hashes, max_events)
    receipt = check('execution', lambda: read_receipt(reader))
    if receipt is None: return finish()
    report['receipt_kind'] = receipt['kind']
    mono = monotonic_receipt(receipt)
    if mono:
        report['clock_source'] = MONOTONIC_SOURCE
        report['gates']['source'] = gate('unknown', 'monotonic_executable_source_binding_unsupported')
    report['run_id'] = run_id = receipt['run_id']
    report['receipt_status'] = receipt['status']
    report['gates']['execution'] = gate('pass' if receipt['status'] == 'completed' else 'fail',
                                     *([] if receipt['status'] == 'completed' else ['partial_or_failed_execution']))
    native = receipt['kind'].startswith('native_')
    binding = check('configuration', lambda: verify_native_configuration(reader, receipt) if native else verify_configuration(reader, receipt))
    if binding is None: return finish()
    if native:
        verify_native(reader, receipt, binding, report, check)
        return finish()
    config, load, start, end = binding

    from scripts.environment_observation import FILES as environment_files, audit_reader as audit_environment_reader
    if environment_files & hashes.keys():
        def environment():
            result = audit_environment_reader(reader, receipt)
            report['observations']['environment'] = result
            return gate(result['status'], *result['reasons'])
        check('environment', environment)
    else:
        report['gates']['environment'] = gate('unknown', 'legacy_without_environment_capture')

    from scripts.engine_collection import FILES as engine_files, audit_reader as audit_engine_reader
    if engine_files & hashes.keys():
        def engine_runtime():
            result = audit_engine_reader(reader, receipt)
            report['observations']['engine_collection'] = result
            return gate(result['status'], *result['reasons'])
        check('engine_collection', engine_runtime)
    else:
        report['gates']['engine_collection'] = gate('unknown', 'legacy_without_engine_capture')

    from scripts.runtime_collection import FILES as runtime_files, audit_reader as audit_runtime_reader
    if runtime_files & hashes.keys():
        def app_runtime():
            result = audit_runtime_reader(reader, receipt)
            report['observations']['app_runtime_collection'] = result
            return gate(result['status'], *result['reasons'])
        check('app_runtime_collection', app_runtime)
    else:
        report['gates']['app_runtime_collection'] = gate('unknown', 'legacy_without_app_runtime_capture')
    from scripts.runtime_resources import FILES as bundle_files, audit_reader as audit_bundle_reader
    if bundle_files <= hashes.keys():
        def runtime_resources():
            result = audit_bundle_reader(reader, receipt)
            report['observations']['runtime_resources'] = result
            for name in ('resources', 'resource_coverage'):
                report['gates'][name] = result[name]
            return result['runtime']
        if check('runtime', runtime_resources) is None:
            for name in ('resources', 'resource_coverage'):
                report['gates'][name] = gate('fail', 'runtime_bundle_invalid')
    else:
        for name in ('runtime', 'resources', 'resource_coverage'):
            report['gates'][name] = gate('unknown', 'multi_domain_capture_unavailable')
    script_names = {'core.mjs', 'workload.mjs'}
    if mono: script_names |= {'monotonic-core.mjs', 'monotonic-bound-core.mjs', 'monotonic-bound-workload.mjs'}
    generator_names = {'generator-source-before.json', 'generator-source-after.json'} | {'generator-'+name for name in script_names}
    def owns_generator_inputs():
        if (generator_names | {'input/load/core.mjs','input/load/workload.mjs'}) & hashes.keys(): return True
        if 'compose.json' not in hashes: return False
        spec = reader.document('compose.json')
        require(isinstance(spec,dict) and isinstance(spec.get('services'),dict) and
                isinstance(spec['services'].get('generator'),dict),'invalid generator service declaration')
        volumes = spec['services']['generator'].get('volumes',[])
        require(isinstance(volumes,list) and all(isinstance(v,dict) for v in volumes),'invalid generator mount declaration')
        inputs = [v['source'] for v in volumes if v.get('target')=='/data']
        require(all(isinstance(source,str) and 0<len(source)<=4096 for source in inputs),'invalid generator input mount source')
        return any(v.get('target')=='/work/load' and v.get('source')==source.rstrip('/')+'/load'
                   for source in inputs for v in volumes)
    intended_capture = check('generator_input', owns_generator_inputs)
    if intended_capture:
        def generator_inputs():
            require(generator_names <= hashes.keys() and generator_names <= receipt['artifact_sha256'].keys(), 'incomplete declared generator capture')
            result = audit_generator_inputs(reader.document('generator-source-before.json'),reader.document('generator-source-after.json'),
                                            {path:reader.bytes(path) for name in script_names for path in ('generator-'+name,'input/load/'+name)},
                                            clock_source=receipt.get('clock_source'))
            report['observations']['generator_inputs'] = result
            return gate('pass')
        check('generator_input', generator_inputs)
    elif intended_capture is False:
        report['gates']['generator_input'] = gate('unknown','legacy_without_generator_capture')
    def events():
        clients = reader.rows('client-events.jsonl', 'client-event')
        routers = reader.rows('router.stdout', 'router-event')
        require(len(clients) == receipt['client_events'], 'receipt/client count mismatch')
        physical = {e['id']: reader.rows(e['id']+'.stdout') for e in config['replicas']['endpoints']}
        result = reconcile_events(clients, routers, physical, run_id=run_id)
        report['observations']['reconciliation'] = result
        report['gates']['physical'] = result['physical']
        trace = event_index(reader.rows('policy-traces.jsonl'), 'policy-trace', run_id)
        index = {r['request_id']: r for r in routers}
        for key, row in trace.items():
            require(key in index and row['winner'] == index[key]['replica_id'] and
                    row['observation_seed'] == config['observations']['seed'] and
                    row['selected_reason'] == index[key]['selected_reason'], 'trace/router/config mismatch')
            ids = {c['replica_id'] for c in row['candidates']}
            require(len(ids) == 2 and ids <= set(physical) and row['winner'] in ids and row['hypothetical_winner'] in ids,
                    'invalid trace candidates')
            winner = next(c for c in row['candidates'] if c['replica_id'] == row['winner'])
            require(winner['n_before'] == index[key]['n_before'] and winner['score_seconds'] == index[key]['score_seconds'] and
                    (row['winner'] != row['hypothetical_winner']) == index[key]['age_changes_winner'], 'trace decision projection mismatch')
        for row in reader.rows('health-events.jsonl', 'health-event'):
            require(row['run_id'] == run_id and row['replica_id'] in physical, 'foreign health record')
        cohort = [c for c in clients if start*1000000 <= c['send_offset_ns'] < end*1000000]
        report['observations']['measurement_client_cohort'] = dict(terminal_count=len(cohort),
                success_native_timing_missing=sum(c['outcome'] == 'success' and c['native_http_duration_ns'] is None for c in cohort))
        return clients
    clients = check('events', events)
    if clients is not None:
        report['gates']['events'] = report['observations']['reconciliation']['reconciliation']
        result = check('generator', lambda: verify_generator(reader, clients, load, run_id, clock_source=receipt.get('clock_source')))
        if result is not None:
            report['gates']['generator'], report['observations']['arrival_counts'], anchors = result
            check('clock_binding', lambda: verify_clock(reader, receipt, anchors, start))
    def timeline():
        result = verify_timeline(reader, config, run_id, start, end)
        if 'compose.json' in hashes or 'service-control.jsonl' in hashes:
            from analysis.study_pause import verify_pause
            pause = verify_pause(reader, receipt, config, start, end, mono)
            if pause is not None:
                report['observations']['service_pause'] = pause
        return result
    check('timeline', timeline)
    return finish()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--max-events', type=int, default=MAX_EVENTS)
    parser.add_argument('--max-files', type=int, default=10000)
    parser.add_argument('--max-bytes', type=int, default=1 << 30)
    for name in ('build','binary','runner'): parser.add_argument('--source-'+name+'-root',type=Path)
    parser.add_argument('--source-repo',type=Path,default=Path.cwd())
    parser.add_argument('--source-go',default='go')
    add_sdk_arguments(parser)
    args = parser.parse_args()
    roots=[args.source_build_root,args.source_binary_root,args.source_runner_root]
    if any(r is not None for r in roots) and not all(r is not None for r in roots): parser.error('all three source roots are required together')
    evidence=None if roots[0] is None else dict(repo=args.source_repo,build_root=roots[0],binary_root=roots[1],runner_root=roots[2],go=args.source_go)
    evidence=attach_sdk(args,parser,evidence)
    result = verify_run(args.input, max_events=args.max_events, max_files=args.max_files, max_bytes=args.max_bytes, source_evidence=evidence)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False))
    # Unknown scientific prerequisites never become a valid-run exit code.
    return 1 if any(g['status'] == 'fail' for g in result['gates'].values()) else 0


if __name__ == '__main__':
    try: raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError):
        print('verify-run: IO/contract/budget failure', file=sys.stderr)
        raise SystemExit(1)
