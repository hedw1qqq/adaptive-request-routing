"""Audit paired owned-app runtime streams; never a global runtime/science seal."""
import base64
import binascii
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from scripts.artifact_retention import load_document
from scripts.runtime_observation import audit_runtime_observation
from scripts.validate_contracts import require, validate_document

FILES = {'runtime-collection.json', 'runtime-probes.jsonl', 'resource-samples.jsonl', 'runtime-summary.json'}
INSPECTION_KEYS = {'inspection_transport', 'inspection_api', 'inspection_endpoint_sha256'}


def closed(value, keys):
    require(isinstance(value, dict) and value.keys() == set(keys.split()), 'runtime collection keys mismatch')


def inspection_metadata(value):
    require(isinstance(value, dict), 'collection metadata object required')
    keys = INSPECTION_KEYS & value.keys()
    if not keys: return None
    require(keys == INSPECTION_KEYS and value['inspection_transport'] == 'pinned_local_engine_api_v1' and
            isinstance(value['inspection_api'], str) and re.fullmatch(r'1\.(?:4[4-9]|5[01])', value['inspection_api']) and
            isinstance(value['inspection_endpoint_sha256'], str) and re.fullmatch('[0-9a-f]{64}', value['inspection_endpoint_sha256']),
            'invalid/partial inspection transport metadata')
    return {key:value[key] for key in INSPECTION_KEYS}


def collection_keys(value, keys):
    inspection_metadata(value)
    closed({k:v for k,v in value.items() if k not in INSPECTION_KEYS}, keys)


def utc_ns(value):
    require(isinstance(value, str), 'runtime timestamp required')
    match = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z', value)
    require(match is not None, 'runtime UTC syntax')
    seconds = datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc)
    return int((seconds - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds()) * 10**9 + int((match[2] or '').ljust(9, '0'))


def metadata(value, kind, run_id):
    require(type(value['schema_version']) is int and value['schema_version'] == 1 and
            type(value['protocol_version']) is int and value['protocol_version'] == 2 and
            value['kind'] == kind and value['run_id'] == run_id and value['research_results'] is False,
            'runtime collection identity mismatch')


def audit_runtime_collection(meta, probes, samples, summary, receipt):
    collection_keys(meta, 'schema_version protocol_version kind run_id project origin_utc interval_ns probe_timeout_ns http_timeout_ns targets offset_definition research_results runtime_verified resource_verified')
    run_id = receipt['run_id']
    metadata(meta, 'owned_app_runtime_collection', run_id)
    require(meta['runtime_verified'] is False and meta['resource_verified'] is False and
            meta['offset_definition'] == 'runner_monotonic_receive_since_receipt_start', 'unverified runtime promotion/definition')
    origin = utc_ns(meta['origin_utc'])
    require(origin == utc_ns(receipt['start_utc']) and meta['project'] == receipt['project'], 'runtime origin/project mismatch')
    for key, lower, upper in [('interval_ns', 10**6, 3600*10**9), ('probe_timeout_ns', 1, 5*10**9), ('http_timeout_ns', 1, 5*10**9)]:
        require(type(meta[key]) is int and lower <= meta[key] <= upper, 'runtime cadence/timeout bound')
    require(isinstance(meta['targets'], list) and 1 <= len(meta['targets']) <= 129, 'runtime target bound')
    targets, ids, origins = {}, set(), set()
    for target in meta['targets']:
        closed(target, 'component binding image_id resources')
        binding = target['binding']
        closed(binding, 'target service container_id admin_origin admin_port')
        component = target['component']
        require(isinstance(component, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', component), 'invalid runtime component')
        require(binding['service'] == binding['target'] == component and component not in targets, 'duplicate/foreign runtime target')
        require(isinstance(binding['container_id'], str) and re.fullmatch('[0-9a-f]{64}', binding['container_id']) and
                binding['container_id'] not in ids and re.fullmatch('sha256:[0-9a-f]{64}', target['image_id']), 'runtime container/image binding')
        url = urlsplit(binding['admin_origin'])
        require(url.scheme == 'http' and url.hostname == '127.0.0.1' and url.port is not None and
                url.username is None and url.password is None and not url.path and not url.query and not url.fragment and
                binding['admin_origin'] not in origins and type(binding['admin_port']) is int and 1 <= binding['admin_port'] <= 65535,
                'runtime admin binding')
        closed(target['resources'], 'cpus memory_mb gomaxprocs')
        targets[component] = target
        ids.add(binding['container_id']); origins.add(binding['admin_origin'])
    closed(summary, 'schema_version protocol_version kind run_id status probe_count unavailable_count skipped_ticks research_results')
    metadata(summary, 'runtime_collection_summary', run_id)
    require(summary['status'] in ('closed', 'cancelled', 'failed', 'initial_failed'), 'runtime terminal summary required')
    for key in ('probe_count', 'unavailable_count', 'skipped_ticks'):
        require(type(summary[key]) is int and summary[key] >= 0, 'invalid runtime summary counter')
    require(len(probes) == len(samples) == summary['probe_count'] and 0 < len(probes) <= 200000, 'unpaired runtime streams')
    unavailable, unknown_fields, previous_verified = 0, 0, -1
    initial, final, last_phase = [], [], 'initial'
    boot_generations, generation_by_boot, counters = {}, {}, {}
    phase_order = {'initial': 0, 'periodic': 1, 'final': 2}
    for ordinal, (probe, sample) in enumerate(zip(probes, samples), 1):
        closed(probe, 'schema_version protocol_version kind run_id project component ordinal phase scheduled_offset_ns sent_offset_ns received_offset_ns verified_offset_ns utc container_before container_after response_bytes_base64 http_status content_type observation failure research_results')
        metadata(probe, 'owned_runtime_probe', run_id)
        component, phase = probe['component'], probe['phase']
        require(component in targets and probe['project'] == meta['project'] and type(probe['ordinal']) is int and probe['ordinal'] == ordinal, 'runtime probe identity/order')
        require(phase in phase_order and phase_order[phase] >= phase_order[last_phase], 'runtime phase order')
        last_phase = phase
        if phase == 'initial': initial.append(component)
        if phase == 'final': final.append(component)
        times = [probe[key] for key in ('scheduled_offset_ns', 'sent_offset_ns', 'received_offset_ns', 'verified_offset_ns')]
        require(all(type(t) is int and t >= 0 for t in times) and times == sorted(times) and times[1] >= previous_verified, 'runtime monotonic bounds')
        previous_verified = times[-1]
        require(utc_ns(probe['utc']) == origin + times[2], 'runtime receipt UTC/offset mismatch')
        target = targets[component]
        for snapshot in (probe['container_before'], probe['container_after']):
            if snapshot is None: continue
            closed(snapshot, 'container_id project service run_id role oneoff status running paused restarting restart_policy image_id started_utc finished_utc exit_code restart_count admin_bindings')
            require(isinstance(snapshot, dict) and snapshot.get('container_id') == target['binding']['container_id'] and
                    snapshot.get('image_id') == target['image_id'] and snapshot.get('project') == meta['project'] and
                    snapshot.get('run_id') == run_id and snapshot.get('service') == component and
                    snapshot.get('role') == ('router' if component == 'router' else 'replica') and
                    snapshot.get('oneoff', '').lower() == 'false' and snapshot.get('restart_policy') == 'no' and
                    type(snapshot.get('restart_count')) is int and snapshot.get('restart_count') == 0 and snapshot.get('paused') is False and snapshot.get('restarting') is False and
                    type(snapshot.get('running')) is bool and snapshot.get('status') == ('running' if snapshot['running'] else 'exited'),
                    'runtime container snapshot mismatch')
            utc_ns(snapshot['started_utc']); utc_ns(snapshot['finished_utc'])
            require(type(snapshot['exit_code']) is int, 'runtime exit status type')
            if snapshot.get('running'):
                require(snapshot.get('admin_bindings') == [{'HostIp': '127.0.0.1', 'HostPort': str(urlsplit(target['binding']['admin_origin']).port)}], 'runtime port mismatch')
        body = probe['response_bytes_base64']
        require(body is None or isinstance(body, str) and len(body) <= 43692, 'runtime raw bound')
        try: raw = base64.b64decode(body, validate=True) if body is not None else b''
        except (ValueError, binascii.Error) as error: raise ValueError('invalid runtime base64') from error
        require(len(raw) <= 32769, 'runtime response bound')
        observation = probe['observation']
        expected = dict(cpu_seconds=None, rss_bytes=None, throttled_seconds=None, host_load=None)
        if observation is None:
            unavailable += 1
            require(isinstance(probe['failure'], str) and probe['failure'] in ('cancelled', 'container_not_running', 'http_unavailable', 'generation_changed', 'owned_transition', 'invalid_runtime_response'), 'unexplained unavailable probe')
        else:
            validate_document('runtime-observation', observation)
            require(probe['failure'] is None and probe['http_status'] == 200 and isinstance(probe['content_type'], str) and
                    probe['content_type'].split(';')[0].strip().lower() == 'application/json' and len(raw) <= 32768,
                    'runtime success contradiction')
            decoded = load_document(raw.decode('utf-8'))
            require(decoded == observation, 'runtime raw/parsed mismatch')
            audit = audit_runtime_observation(decoded, run_id, component, resources=target['resources'])
            require(decoded['goos'] == 'linux' and decoded['goarch'] == 'amd64', 'runtime app platform mismatch')
            before, after = probe['container_before'], probe['container_after']
            require(before is not None and after is not None and before['running'] is True and after['running'] is True and
                    before['started_utc'] == after['started_utc'], 'unverified probe generation')
            generation = before['started_utc']; boot = decoded['boot_id']
            utc_ns(generation)
            key = (component, generation)
            require(boot_generations.get(key, boot) == boot, 'one generation has multiple runtime boots')
            require(generation_by_boot.get((component, boot), generation) == generation, 'runtime boot reused across generations')
            boot_generations[key] = boot
            generation_by_boot[(component, boot)] = generation
            for field in ('process_cpu_seconds', 'cgroup_cpu_seconds', 'cgroup_throttled_seconds'):
                value = decoded[field]; counter = (component, boot, field)
                if value is not None:
                    require(value >= counters.get(counter, value), 'same-boot runtime counter regressed')
                    counters[counter] = value
            unknown_fields += len(audit['unavailable'])
            expected = dict(cpu_seconds=decoded['process_cpu_seconds'], rss_bytes=decoded['process_rss_bytes'],
                            throttled_seconds=decoded['cgroup_throttled_seconds'], host_load=decoded['host_load'])
        validate_document('resource-sample', sample)
        require(type(sample['schema_version']) is int and type(sample['protocol_version']) is int and type(sample['offset_ns']) is int and
                sample['run_id'] == run_id and sample['component'] == component and sample['offset_ns'] == times[2] and
                sample['utc'] == probe['utc'] and all(sample[k] == v for k, v in expected.items()), 'runtime sample projection mismatch')
    require(unavailable == summary['unavailable_count'], 'runtime unavailable count mismatch')
    ordered = sorted(targets)
    if summary['status'] == 'initial_failed':
        require(last_phase == 'initial' and initial == ordered[:len(initial)] and len(initial) <= len(ordered), 'invalid partial initial capture')
    else:
        require(initial == ordered, 'missing ordered initial capture')
    require(summary['status'] != 'closed' or final == ordered, 'missing ordered final capture')
    return dict(kind='owned_app_runtime_collection_audit', status='unknown' if unavailable or unknown_fields or summary['status'] != 'closed' else 'pass',
                reasons=['partial_or_unavailable_app_observations'] if unavailable or unknown_fields or summary['status'] != 'closed' else [],
                probe_count=len(probes), unavailable_count=unavailable, unavailable_fields=unknown_fields, skipped_ticks=summary['skipped_ticks'],
                scope='app_stream_consistency', runtime_verified=False, resource_verified=False, research_results=False)


def audit_reader(reader, receipt):
    require(FILES <= reader.hashes.keys() and FILES <= receipt['artifact_sha256'].keys(), 'incomplete runtime capture')
    return audit_runtime_collection(reader.document('runtime-collection.json'), reader.rows('runtime-probes.jsonl'),
                                    reader.rows('resource-samples.jsonl'), reader.document('runtime-summary.json'), receipt)
