"""Multi-domain consistency and discrete sampling support; no scientific seal."""
import hashlib
import json

from scripts.runtime_collection import audit_runtime_collection, utc_ns, closed, inspection_metadata, FILES as APP_FILES
from scripts.engine_collection import audit_engine_collection, FILES as ENGINE_FILES, COMPONENTS
from scripts.environment_observation import audit_environment_pair, FILES as ENV_FILES
from scripts.runtime_observation import cpu_set
from scripts.validate_contracts import require, validate_document

FILES = APP_FILES | ENGINE_FILES | ENV_FILES
POLICY = dict(id='runtime_resources_v2', max_gap_interval_multiple=2,
              support='bounded_request_interval', brackets='entirely_outside_window',
              generation='no_cross_generation_cost', scientific_eligibility=False,
              cpu_bandwidth='created_hostconfig_requests_not_runtime_enforcement')


def gate(reasons):
    return dict(status='unknown' if reasons else 'pass', reasons=sorted(set(reasons)))


def cpu_bandwidth_request(observed,requested):
    require(isinstance(observed,dict) and isinstance(requested,dict),'CPU bandwidth settings/spec objects required')
    require(not {'cpus','cpu_quota','cpu_period'} & requested.keys(),'unsupported main Compose bandwidth request')
    if 'cpu_bandwidth' not in observed:
        return dict(status='unknown',reasons=['cpu_bandwidth_not_observed'],observed=None)
    value=observed['cpu_bandwidth']
    closed(value,'nano_cpus quota_us period_us')
    require(all(type(v) is int and -(1<<63)<=v<(1<<63) for v in value.values()),'invalid CPU bandwidth numeric values')
    require(value['nano_cpus']==0 and value['quota_us'] in (0,-1) and value['period_us']>=0,'unexpected main CPU bandwidth limit')
    return dict(status='pass',reasons=[],observed=value.copy())


def sampling_support(rows, start, end, interval):
    require(all(type(v) is int for v in (start,end,interval)) and 0 <= start < end and interval > 0, 'invalid sampling window')
    previous = -1
    for lo, hi, generation in rows:
        require(type(lo) is int and type(hi) is int and 0 <= lo <= hi and lo >= previous and
                isinstance(generation,str) and generation, 'invalid sampling support/order')
        previous = hi
    left = [i for i,r in enumerate(rows) if r[1] <= start]
    right = [i for i,r in enumerate(rows) if r[0] >= end]
    reasons = []
    if not left: reasons.append('missing_left_bracket')
    if not right: reasons.append('missing_right_bracket')
    selected = [] if reasons else rows[left[-1]:right[0]+1]
    worst = max((b[1]-a[0] for a,b in zip(selected,selected[1:])), default=None)
    generations = {r[2] for r in selected}
    if len(generations) > 1: reasons.append('generation_transition')
    if worst is not None and worst > POLICY['max_gap_interval_multiple']*interval: reasons.append('sampling_gap')
    return dict(gate(reasons), observation_count=len(rows), in_window_count=sum(lo <= end and hi >= start for lo,hi,_ in rows),
                max_worst_gap_ns=worst, max_allowed_gap_ns=2*interval, generation_count=len(generations),
                left_bracket=None if not left else list(rows[left[-1]][:2]), right_bracket=None if not right else list(rows[right[0]][:2]))


def audit_bundle(data, receipt):
    validate_document('compose-monotonic-execution' if receipt.get('kind') == 'owned_compose_monotonic_functional_execution'
                      else 'compose-execution', receipt)
    c, spec, settings = data['config'], data['compose'], data['settings']
    validate_document('config', c)
    run, project = receipt['run_id'], receipt['project']
    ownership = data['ownership']
    created = [r for r in ownership if r['phase']=='created']
    require(len(created)==1 and created[0]['creation_verified'] is True, 'runtime creation ledger')
    created = created[0]
    require(created['run_id']==run and created['project']==project, 'runtime foreign creation')
    apps = {'router'} | {e['id'] for e in c['replicas']['endpoints']}
    expected = apps | set(COMPONENTS)
    require(set(spec['services'])==set(created['container_ids'])==expected, 'runtime missing/foreign component')
    require(len(settings)==len(expected) and {s['service'] for s in settings}==expected, 'runtime settings coverage')
    by_name = {s['service']:s for s in settings}
    app_meta, app_probes, app_samples, app_summary = data['app']
    engine_meta, engine_probes, engine_samples, engine_summary = data['engine']
    require(inspection_metadata(app_meta) == inspection_metadata(engine_meta), 'app/engine inspection transport mismatch')
    env_before, env_after = data['environment']
    app_audit = audit_runtime_collection(app_meta,app_probes,app_samples,app_summary,receipt)
    engine_audit = audit_engine_collection(engine_meta,engine_probes,engine_samples,engine_summary,receipt,created,settings,data['generator_states'])
    env_audit = audit_environment_pair(env_before,env_after,ownership,receipt)
    require({t['component'] for t in app_meta['targets']}==apps, 'runtime app target coverage')
    interval = c['observations']['scrape_interval_ms']*10**6
    require(app_meta['interval_ns']==engine_meta['interval_ns']==interval, 'runtime cadence/config mismatch')
    bandwidth={}
    for name in expected:
        requested, observed = spec['services'][name], by_name[name]
        bandwidth[name]=cpu_bandwidth_request(observed,requested)
        require(observed['container_id']==created['container_ids'][name] and cpu_set(observed['cpu_set'])==cpu_set(requested['cpuset']) and
                type(observed['memory_bytes']) is int and type(requested['mem_limit']) is int and observed['memory_bytes']==requested['mem_limit'] and
                observed['env_gomaxprocs']==requested['environment']['GOMAXPROCS'], 'runtime settings/spec mismatch')
        if requested['image'].startswith('sha256:'): require(observed['image_id']==requested['image'], 'runtime settings/requested image mismatch')
        group = 'router' if name=='router' else 'replica' if name in apps else 'generator' if name=='generator' else None
        if group is not None:
            resource = c['resources'][group]
            require(cpu_set(requested['cpuset'])==cpu_set(resource['cpus']) and requested['mem_limit']==resource['memory_mb']*(1<<20) and
                    requested['environment']['GOMAXPROCS']==str(resource['gomaxprocs']), 'runtime requested resources/config mismatch')
    for target in app_meta['targets']:
        name = target['component']
        resource = c['resources']['router' if name=='router' else 'replica']
        require(target['resources']==resource and target['binding']['container_id']==created['container_ids'][name] and
                target['image_id']==by_name[name]['image_id'], 'runtime app target/config/settings mismatch')
    startup = data['startup']
    require(len(startup)==len(apps), 'runtime startup count')
    seen = set()
    for row in startup:
        name = row['replica_id'] or 'router'
        require(name in apps and name not in seen and row['run_id']==run and row['kind']=='service_configuration' and
                row['role']==('router' if name=='router' else 'replica'), 'runtime startup identity')
        seen.add(name)
        resource = c['resources']['router' if name=='router' else 'replica']
        require(type(row['gomaxprocs']) is int and row['gomaxprocs']==resource['gomaxprocs'] and row['startup']['requested_resources']==resource and
                row['startup']['config_sha256']==data['config_sha256'], 'runtime startup/config mismatch')
    runtime_missing = list(env_audit['unavailable'])
    resource_missing = [name+'.cpu_bandwidth_not_observed' for name,v in bandwidth.items() if v['status']=='unknown']
    observations = {name:[] for name in expected}
    facts = {name:dict(container_id=created['container_ids'][name], image_id=by_name[name]['image_id'], app_observations=0, engine_observations=0,cpu_bandwidth=bandwidth[name]) for name in sorted(expected)}
    engine_host, models = env_before['engine'], set()
    for probe in app_probes:
        name, value = probe['component'], probe['observation']
        if value is None: continue
        facts[name]['app_observations'] += 1
        if engine_host is None: runtime_missing.append('engine_environment_unavailable')
        else:
            for field, wanted in [('kernel',engine_host['kernel']),('host_logical_cpus',engine_host['logical_cpus']),('host_ram_bytes',engine_host['ram_bytes']),
                                  ('cgroup_version','v'+engine_host['cgroup_version'] if engine_host['cgroup_version'] else None)]:
                if value[field] is None or wanted is None: runtime_missing.append(name+'.'+field)
                else: require(value[field]==wanted, 'app/engine machine domain mismatch')
        if value['cpu_model'] is not None: models.add(value['cpu_model'])
        require(len(models)<=1, 'app CPU model domain changed')
        for field in ('process_allowed_cpus','cgroup_effective_cpus','cgroup_memory_limit_bytes','process_cpu_seconds','process_rss_bytes','cgroup_throttled_seconds'):
            if value[field] is None: resource_missing.append(name+'.'+field)
        if all(value[f] is not None for f in ('process_cpu_seconds','process_rss_bytes','cgroup_throttled_seconds')):
            observations[name].append((probe['sent_offset_ns'],probe['received_offset_ns'],value['boot_id']))
    endpoint = env_before['endpoint_sha256']
    for probe in engine_probes:
        row, name = probe['observation'], probe['component']
        require(row['endpoint_sha256']==endpoint and row['context']==env_before['context'] and row['daemon_id']==env_before['daemon_id'], 'engine/environment endpoint domain mismatch')
        if engine_host is not None:
            require(row['server_api']==engine_host['versions']['server_api_version'], 'engine/environment server API mismatch')
        value = row['values']
        if value is None: continue
        facts[name]['engine_observations'] += 1
        limit = value['memory_limit_bytes']
        if limit is None: resource_missing.append(name+'.memory_limit_bytes')
        else: require(limit==by_name[name]['memory_bytes'], 'observed engine memory limit mismatch')
        for field in ('cpu_seconds','throttled_seconds','memory_usage_bytes'):
            if value[field] is None: resource_missing.append(name+'.'+field)
        if all(value[f] is not None for f in ('cpu_seconds','throttled_seconds','memory_usage_bytes')):
            observations[name].append((probe['started_offset_ns'],probe['finished_offset_ns'],row['expected_generation']))
    for name in apps:
        if not facts[name]['app_observations']: resource_missing.append(name+'.no_app_observations')
    for name in COMPONENTS:
        resource_missing.extend((name+'.effective_affinity_not_observed',name+'.actual_gomaxprocs_not_observed'))
        if not facts[name]['engine_observations']: resource_missing.append(name+'.no_engine_observations')
    bound = data['binding']
    resolution = data['resolution']
    warmup_ms, end_ms = resolution['measurement_start_offset_ms'], resolution['measurement_end_offset_ms']
    require(type(warmup_ms) is int and type(end_ms) is int and 0 <= warmup_ms < end_ms and resolution['config']==c and
            receipt['measurement_duration_ms']==end_ms-warmup_ms==sum(s['duration_s'] for s in c['arrivals']['stages'])*1000, 'runtime resolution/measurement mismatch')
    mono = receipt.get('clock_source') == 'k6_go_monotonic_spike_v1'
    validate_document('producer-monotonic-binding' if mono else 'producer-binding',bound)
    require(bound['producer']['run_id']==run and bound['estimated_measurement_origin_utc']==receipt['estimated_measurement_origin_utc'] and
            bound['warmup_ns']==warmup_ms*10**6 and type(receipt['measurement_duration_ms']) is int and receipt['measurement_duration_ms']>0, 'runtime measurement binding')
    origin = data['clock_origin']
    start = end = None
    if origin is not None:
        closed(origin,'schema_version protocol_version kind run_id receipt_origin_utc host_launch_utc launch_offset_ns research_results')
        require(type(origin['schema_version']) is int and origin['schema_version']==1 and type(origin['protocol_version']) is int and origin['protocol_version']==2 and
                origin['kind']=='producer_clock_origin' and origin['run_id']==run and origin['research_results'] is False and origin['receipt_origin_utc']==receipt['start_utc'] and
                origin['host_launch_utc']==bound['host_launch_utc'] and type(origin['launch_offset_ns']) is int and 0<=origin['launch_offset_ns']<=15*60*10**9, 'invalid producer monotonic origin')
        start = origin['launch_offset_ns']+bound['conditional_lower_ns']+bound['warmup_ns']
        end = origin['launch_offset_ns']+bound['conditional_upper_ns']+bound['warmup_ns']+receipt['measurement_duration_ms']*10**6
        require(0<=start<end, 'runtime measurement offsets')
    support = {name:(dict(status='unknown',reasons=['monotonic_origin_not_observed'],observation_count=len(rows)) if origin is None else sampling_support(rows,start,end,interval)) for name,rows in sorted(observations.items())}
    coverage_missing = [name+'.'+why for name,v in support.items() for why in v['reasons']]
    if receipt['status']!='completed': coverage_missing.append('execution_not_completed')
    for summary in (app_summary,engine_summary):
        if summary['status']!='closed': coverage_missing.append(summary['kind']+'.not_closed')
    transitions = []
    for row in data['timeline']:
        validate_document('timeline',row)
        require(row['run_id']==run, 'runtime foreign timeline')
        if row['action'] in ('stop','start') and row['phase']=='measurement':
            transitions.append(dict(target=row['target'],action=row['action'],outcome=row['outcome'],lower_ns=row['actual_lower_offset_ns'],upper_ns=row['actual_upper_offset_ns']))
    policy_bytes = json.dumps(POLICY,sort_keys=True,separators=(',',':')).encode()
    return dict(schema_version=1,protocol_version=2,kind='runtime_resource_verification',run_id=run,
                policy=POLICY.copy(),policy_sha256=hashlib.sha256(policy_bytes).hexdigest(),
                runtime=gate(runtime_missing),resources=gate(resource_missing),resource_coverage=gate(coverage_missing),
                components=facts,sampling_support=support,measurement_window=dict(start_offset_ns=start,end_offset_ns=end,clock_basis='conditional_model',
                absolute_clock_error_bound_ns=bound['clock_error_bound_ns']),process_transitions=transitions,
                collection_audits=dict(app=app_audit,engine=engine_audit,environment=env_audit),
                research_results=False,h1_eligible=False,h2_eligible=False)


def load_bundle(reader, receipt):
    require(FILES <= reader.hashes.keys() and FILES <= receipt['artifact_sha256'].keys(), 'incomplete multi-domain runtime capture')
    has_origin = 'producer-clock-origin.json' in reader.hashes
    require(has_origin == ('producer-clock-origin.json' in receipt['artifact_sha256']), 'unbound producer monotonic origin')
    mono = receipt.get('clock_source') == 'k6_go_monotonic_spike_v1'
    require(receipt.get('kind') == ('owned_compose_monotonic_functional_execution' if mono else 'owned_compose_functional_execution') and
            (mono or 'clock_source' not in receipt), 'runtime receipt clock source mismatch')
    data = dict(config=reader.document('resolved-config.json','config'),resolution=reader.document('resolution.json'),compose=reader.document('compose.json'),settings=reader.document('settings.json'),
                ownership=reader.rows('ownership.jsonl'),startup=reader.rows('startup-observations.jsonl'),generator_states=reader.rows('generator-states.jsonl'),
                binding=reader.document('producer-monotonic-binding.json' if mono else 'producer-binding.json',
                                        'producer-monotonic-binding' if mono else 'producer-binding'),timeline=reader.rows('timeline.jsonl','timeline'),
                config_sha256=hashlib.sha256(reader.bytes('resolved-config.json').rstrip(b'\n')).hexdigest(),
                clock_origin=reader.document('producer-clock-origin.json') if 'producer-clock-origin.json' in reader.hashes else None)
    data['app'] = (reader.document('runtime-collection.json'),reader.rows('runtime-probes.jsonl'),reader.rows('resource-samples.jsonl'),reader.document('runtime-summary.json'))
    data['engine'] = (reader.document('engine-collection.json'),reader.rows('engine-probes.jsonl'),reader.rows('engine-resource-samples.jsonl'),reader.document('engine-summary.json'))
    data['environment'] = reader.document('environment-before.json'),reader.document('environment-after.json')
    return data


def audit_reader(reader, receipt):
    return audit_bundle(load_bundle(reader,receipt),receipt)
