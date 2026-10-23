"""Audit supplementary Engine streams without promoting global resource gates."""
from scripts.engine_stats_observation import audit_engine_stats
from scripts.runtime_collection import closed, utc_ns, collection_keys, inspection_metadata
from scripts.validate_contracts import require

FILES = {'engine-collection.json', 'engine-probes.jsonl', 'engine-resource-samples.jsonl', 'engine-summary.json'}
COMPONENTS = ['generator', 'clock-relay', 'prometheus', 'grafana']


def versions(row):
    require(type(row['schema_version']) is int and row['schema_version'] == 1 and
            type(row['protocol_version']) is int and row['protocol_version'] == 2, 'engine version type/value')


def audit_engine_collection(meta, probes, samples, summary, receipt, created, settings, generator_states):
    collection_keys(meta, 'schema_version protocol_version kind run_id project origin_utc interval_ns request_timeout_ns targets cpu_scope memory_scope offset_definition research_results runtime_verified resource_verified')
    inspection = inspection_metadata(meta)
    versions(meta)
    run, project = receipt['run_id'], receipt['project']
    require(meta['schema_version'] == 1 and meta['protocol_version'] == 2 and meta['kind'] == 'owned_engine_collection' and
            meta['run_id'] == run and meta['project'] == project and all(meta[k] is False for k in ('research_results','runtime_verified','resource_verified')), 'engine metadata identity/gates')
    require(meta['cpu_scope'] == 'container_cgroup' and meta['memory_scope'] == 'container_cgroup_including_cache' and
            meta['offset_definition'] == 'runner_monotonic_finished_since_receipt_start', 'engine domain definition')
    origin = utc_ns(meta['origin_utc'])
    require(origin == utc_ns(receipt['start_utc']) and type(meta['interval_ns']) is int and 10**6 <= meta['interval_ns'] <= 3600*10**9 and
            type(meta['request_timeout_ns']) is int and meta['request_timeout_ns'] == 5*10**9, 'engine cadence/origin')
    require(isinstance(meta['targets'], list) and [t['component'] for t in meta['targets']] == COMPONENTS, 'engine fixed targets')
    targets = {t['component']:t for t in meta['targets']}
    images = {s['service']:s['image_id'] for s in settings}
    require(len(images) == len(settings), 'duplicate engine settings')
    for component, target in targets.items():
        closed(target, 'component container_id image_id role')
        require(target['container_id'] == created['container_ids'][component] and target['image_id'] == images[component] and target['role'] == component, 'engine target/ledger/settings mismatch')
    generations = set()
    for state in generator_states:
        container = state['inspection']['container']
        require(state['context'] == created['context'] and state['daemon_id'] == created['daemon_id'] and container['container_id'] == targets['generator']['container_id'] and
                container['project'] == project and container['run_id'] == run and container['image_id'] == images['generator'], 'engine generator state binding')
        if container['started_utc'] != '0001-01-01T00:00:00Z': generations.add(container['started_utc'])
    require(len(generations) <= 1, 'generator restarted across collection')
    closed(summary, 'schema_version protocol_version kind run_id status probe_count unavailable_count skipped_ticks research_results')
    versions(summary)
    require(summary['schema_version'] == 1 and summary['protocol_version'] == 2 and summary['kind'] == 'engine_collection_summary' and summary['run_id'] == run and
            summary['research_results'] is False and summary['status'] in ('closed','cancelled','failed','initial_failed'), 'engine summary metadata')
    for key in ('probe_count','unavailable_count','skipped_ticks'):
        require(type(summary[key]) is int and summary[key] >= 0, 'engine summary count type')
    require(len(probes) == len(samples) == summary['probe_count'] and probes, 'engine paired count mismatch')
    last_phase, previous_end, unavailable, unknown = -1, 0, 0, 0
    counters, initial, final = {}, [], []
    batch_phase, batch_due, last_periodic = None, None, None
    skipped_between, domains, auxiliary_generations = 0, set(), {}
    for index, (probe, sample) in enumerate(zip(probes, samples)):
        closed(probe, 'schema_version protocol_version kind run_id project component ordinal phase scheduled_offset_ns started_offset_ns finished_offset_ns utc observation')
        versions(probe)
        component = COMPONENTS[index % 4]
        require(probe['schema_version'] == 1 and probe['protocol_version'] == 2 and probe['kind'] == 'owned_engine_stats_probe' and probe['run_id'] == run and
                probe['project'] == project and probe['component'] == component and type(probe['ordinal']) is int and probe['ordinal'] == index+1, 'engine probe identity/order')
        phase = probe['phase']
        require(phase in ('initial','periodic','final'), 'engine phase')
        rank = ('initial','periodic','final').index(phase)
        require(rank >= last_phase, 'engine phase regressed')
        last_phase = rank
        due, start, end = (probe[k] for k in ('scheduled_offset_ns','started_offset_ns','finished_offset_ns'))
        require(all(type(t) is int and t >= 0 for t in (due,start,end)) and previous_end <= start <= end and due <= start and
                utc_ns(probe['utc']) == origin+end and origin+end <= utc_ns(receipt['end_utc']), 'engine monotonic offsets')
        previous_end = end
        if index % 4 == 0:
            batch_phase, batch_due = phase, due
            if phase == 'periodic':
                if last_periodic is not None:
                    gap = due-last_periodic
                    require(gap > 0 and gap % meta['interval_ns'] == 0, 'engine periodic grid')
                    skipped_between += gap//meta['interval_ns']-1
                last_periodic = due
        require((phase,due) == (batch_phase,batch_due), 'partial/reordered engine batch')
        if phase == 'initial': initial.append(component)
        if phase == 'final': final.append(component)
        row = probe['observation']
        report = audit_engine_stats(row)
        if inspection is not None:
            require(row['api'] == inspection['inspection_api'] and row['endpoint_sha256'] == inspection['inspection_endpoint_sha256'],
                    'engine inspection transport/sample binding mismatch')
        require(row['duration_ns'] <= end-start, 'engine read duration exceeds outer monotonic support')
        require(row['run_id'] == run and row['project'] == project and row['target'] == targets[component] and
                row['context'] == created['context'] and row['daemon_id'] == created['daemon_id'], 'engine observation binding')
        domains.add((row['endpoint_sha256'],row['api'],row['server_api'],row['minimum_api']))
        require(len(domains) == 1, 'engine endpoint/API changed')
        if component != 'generator':
            require(row['expected_generation'] and auxiliary_generations.get(component,row['expected_generation']) == row['expected_generation'], 'engine auxiliary generation changed')
            auxiliary_generations[component] = row['expected_generation']
        if component == 'generator' and row['expected_generation']:
            require(row['expected_generation'] in generations, 'unregistered engine generator generation')
        values, failure = row['values'], row['failure']
        if values is None: unavailable += 1
        if report['status'] == 'unknown': unknown += 1
        expected = dict(cpu_seconds=None, rss_bytes=None, throttled_seconds=None, host_load=None, cgroup_memory_usage_bytes=None, cgroup_memory_limit_bytes=None)
        if values is not None:
            expected.update(cpu_seconds=values['cpu_seconds'], throttled_seconds=values['throttled_seconds'], cgroup_memory_usage_bytes=values['memory_usage_bytes'], cgroup_memory_limit_bytes=values['memory_limit_bytes'])
            for key in ('cpu_seconds','throttled_seconds'):
                value = values[key]
                identity = component, row['expected_generation'], key
                if value is not None:
                    require(value >= counters.get(identity, value), 'engine cumulative counter regressed')
                    counters[identity] = value
        closed(sample, 'schema_version protocol_version run_id component offset_ns utc cpu_seconds rss_bytes throttled_seconds host_load cgroup_memory_usage_bytes cgroup_memory_limit_bytes reasons')
        versions(sample)
        require(sample['schema_version'] == 1 and sample['protocol_version'] == 2 and sample['run_id'] == run and sample['component'] == component and
                type(sample['offset_ns']) is int and sample['offset_ns'] == end and sample['utc'] == probe['utc'], 'engine sample identity/time')
        for key, value in expected.items():
            actual = sample[key]
            require(actual == value and (value is None and actual is None or type(value) is int and type(actual) is int or
                    type(value) is float and type(actual) in (int,float)), 'engine sample value/type mismatch')
        reasons = {k: 'not_observed' if k in ('rss_bytes','host_load') else failure or 'field_unavailable' for k,v in expected.items() if v is None}
        require(sample['reasons'] == reasons, 'engine sample reasons mismatch')
    require(summary['unavailable_count'] == unavailable, 'engine unavailable total mismatch')
    require(summary['skipped_ticks'] >= skipped_between, 'engine skipped ticks contradict periodic grid')
    require(initial == (COMPONENTS[:len(initial)] if summary['status'] == 'initial_failed' else COMPONENTS), 'engine initial coverage')
    require(summary['status'] != 'closed' or final == COMPONENTS, 'engine final coverage')
    return dict(kind='owned_engine_collection_audit', status='unknown' if unknown or summary['status'] != 'closed' else 'pass',
                reasons=['partial_or_unavailable_engine_observations'] if unknown or summary['status'] != 'closed' else [], probe_count=len(probes),
                unavailable_count=unavailable, skipped_ticks=summary['skipped_ticks'], scope='engine_stream_consistency', runtime_verified=False, resource_verified=False, research_results=False)


def audit_reader(reader, receipt):
    require(FILES <= reader.hashes.keys() and FILES <= receipt['artifact_sha256'].keys(), 'incomplete engine collection')
    ownership = reader.rows('ownership.jsonl')
    created = [r for r in ownership if r['phase'] == 'created']
    require(len(created) == 1 and created[0]['creation_verified'] is True, 'engine creation ledger')
    return audit_engine_collection(reader.document('engine-collection.json'), reader.rows('engine-probes.jsonl'), reader.rows('engine-resource-samples.jsonl'),
                                   reader.document('engine-summary.json'), receipt, created[0], reader.document('settings.json'), reader.rows('generator-states.jsonl'))
