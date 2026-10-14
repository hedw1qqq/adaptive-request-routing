"""Independent engine/runner environment consistency; no global validity seal."""
import base64
import binascii
import re
import unicodedata

from scripts.artifact_retention import load_document
from scripts.runtime_collection import closed, utc_ns
from scripts.validate_contracts import require

FILES = {'environment-before.json', 'environment-after.json'}
INFO_KEYS = 'daemon_id server_version os_type os architecture kernel logical_cpus ram_bytes cgroup_version cgroup_driver'
VERSION_KEYS = 'client_version client_goos client_goarch client_api_version server_version server_goos server_goarch server_api_version'
ENGINE_KEYS = INFO_KEYS + ' cpu_model versions compose_version virtualization power_plan isolation reasons'
RUNNER_KEYS = 'goos goarch go_version gomaxprocs available_logical_cpus cpu_count_scope kernel cpu_model ram_bytes virtualization power_plan isolation reasons'


def text(value, limit=512, empty=False):
    require(isinstance(value, str) and len(value.encode('utf-8')) <= limit and (empty or value.strip()) and
            all(unicodedata.category(c) != 'Cc' for c in value), 'invalid bounded environment text')


def raw_bytes(value, limit):
    require(value is None or isinstance(value, str) and len(value) <= 4*((limit+3)//3), 'environment raw bound')
    try: result = b'' if value is None else base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as error: raise ValueError('invalid environment base64') from error
    require(len(result) <= limit, 'environment raw bound')
    return result


def reasons(value, fields):
    require(isinstance(value['reasons'], dict) and value['reasons'].keys() <= set(fields), 'unregistered environment reason')
    for field in fields:
        if value[field] is None:
            require(value['reasons'].get(field) in ('not_observed', 'unavailable', 'unsupported', 'unsupported_or_unavailable', 'unavailable_or_invalid'), 'unexplained environment unknown')
        else:
            require(field not in value['reasons'], 'contradictory environment reason')
            if field != 'ram_bytes': text(value[field])


def audit_record(value, phase, receipt):
    closed(value, 'schema_version protocol_version kind run_id project phase observed_utc read_duration_ns context endpoint_sha256 daemon_id engine_info_bytes_base64 engine_version_bytes_base64 compose_version_bytes_base64 engine runner failure research_results runtime_verified resource_verified')
    require(type(value['schema_version']) is int and value['schema_version'] == 1 and type(value['protocol_version']) is int and value['protocol_version'] == 2 and
            value['kind'] == 'run_environment_observation' and value['run_id'] == receipt['run_id'] and value['project'] == receipt['project'] and value['phase'] == phase,
            'environment metadata mismatch')
    require(all(value[k] is False for k in ('research_results', 'runtime_verified', 'resource_verified')), 'environment promoted unverified gates')
    text(value['context']); text(value['daemon_id'])
    require(isinstance(value['endpoint_sha256'], str) and re.fullmatch('[0-9a-f]{64}', value['endpoint_sha256']), 'environment endpoint binding')
    require(type(value['read_duration_ns']) is int and 0 <= value['read_duration_ns'] < 2**63, 'environment duration bound')
    observed = utc_ns(value['observed_utc'])
    require(utc_ns(receipt['start_utc']) <= observed <= utc_ns(receipt['end_utc']), 'environment outside execution bounds')
    raw = [raw_bytes(value[name], limit) for name, limit in [('engine_info_bytes_base64', 8193), ('engine_version_bytes_base64', 4097), ('compose_version_bytes_base64', 129)]]
    unknown = []
    host = value['runner']
    if host is not None:
        closed(host, RUNNER_KEYS)
        for field in ('goos', 'goarch', 'go_version'): text(host[field], 128)
        require(re.fullmatch(r'go[0-9]+\.[0-9]+\.[0-9]+', host['go_version']), 'environment compiler syntax')
        require(type(host['gomaxprocs']) is int and 1 <= host['gomaxprocs'] <= 65536 and
                type(host['available_logical_cpus']) is int and 1 <= host['available_logical_cpus'] <= 65536 and
                host['cpu_count_scope'] == 'process_start_available_logical_cpus', 'runner CPU scope/bound')
        fields = ('kernel', 'cpu_model', 'ram_bytes', 'virtualization', 'power_plan', 'isolation')
        reasons(host, fields)

        for field in ('virtualization', 'power_plan', 'isolation'):
            require(host[field] is None and host['reasons'].get(field) == 'not_observed', 'unobserved runner fact filled')
        require(host['ram_bytes'] is None or type(host['ram_bytes']) is int and 0 < host['ram_bytes'] < 2**64, 'runner RAM bound')
        unknown.extend('runner.'+f for f in fields if host[f] is None)
    if value['failure'] is not None:
        require(value['failure'] == 'environment_observation_failed' and value['engine'] is None, 'untrusted partial environment promoted')
        return unknown + ['capture_failed'], None
    require(host is not None, 'missing runner observation')
    require(0 < len(raw[0]) <= 8192 and 0 < len(raw[1]) <= 4096 and 0 < len(raw[2]) <= 128, 'incomplete environment raw')
    info, versions = [load_document(b.decode('utf-8')) for b in raw[:2]]
    closed(info, INFO_KEYS); closed(versions, VERSION_KEYS)
    for field in info:
        if field not in ('logical_cpus', 'ram_bytes'): text(info[field], empty=True)
    for field in versions: text(versions[field])
    require(type(info['logical_cpus']) is int and 1 <= info['logical_cpus'] <= 65536 and
            type(info['ram_bytes']) is int and 0 < info['ram_bytes'] < 2**64, 'engine resource bound')
    require(info['daemon_id'] == value['daemon_id'] and info['server_version'] == versions['server_version'] and
            info['os_type'] == versions['server_goos'] == 'linux' and info['architecture'] in ('x86_64', 'amd64') and
            versions['server_goarch'] == 'amd64', 'engine identity/platform/version disagreement')
    for field in ('daemon_id', 'server_version', 'os', 'architecture'): text(info[field])
    compose = raw[2].decode('utf-8').strip(); text(compose)
    engine = value['engine']; closed(engine, ENGINE_KEYS)
    expected = info | dict(kernel=info['kernel'] or None, cgroup_driver=info['cgroup_driver'] or None,
                          cgroup_version=info['cgroup_version'] if info['cgroup_version'] in ('1', '2') else None,
                          versions=versions, compose_version=compose, cpu_model=None, virtualization=None, power_plan=None, isolation=None)
    for field, actual in expected.items():
        require(type(engine[field]) is type(actual) and engine[field] == actual, 'raw/parsed environment projection mismatch')
    # Nested versions are validated separately to prevent False == 0 equality.
    closed(engine['versions'], VERSION_KEYS)
    for field in engine['versions']: text(engine['versions'][field])
    fields = ('kernel', 'cgroup_version', 'cgroup_driver', 'cpu_model', 'virtualization', 'power_plan', 'isolation')
    reasons(engine, fields)
    unknown.extend('engine.'+f for f in fields if engine[f] is None)
    return unknown, (info, versions, compose)


def audit_environment_pair(before, after, ownership, receipt):
    unknown_before, raw_before = audit_record(before, 'before', receipt)
    unknown_after, raw_after = audit_record(after, 'after', receipt)
    require(utc_ns(before['observed_utc']) <= utc_ns(after['observed_utc']), 'environment phase order')
    for field in ('run_id', 'project', 'context', 'daemon_id', 'endpoint_sha256'):
        require(before[field] == after[field], 'environment binding changed')
    created = [row for row in ownership if row['phase'] == 'created']
    require(len(created) == 1 and created[0]['creation_verified'] is True and
            created[0]['run_id'] == receipt['run_id'] and created[0]['project'] == receipt['project'] and
            created[0]['context'] == before['context'] and created[0]['daemon_id'] == before['daemon_id'], 'environment not bound to owned creation')
    if raw_before is not None and raw_after is not None: require(raw_before == raw_after, 'engine environment changed')
    b, a = before['runner'], after['runner']
    if b is not None and a is not None:
        for field in ('goos', 'goarch', 'go_version', 'gomaxprocs', 'available_logical_cpus', 'cpu_count_scope', 'kernel', 'cpu_model', 'ram_bytes'):
            if b[field] is not None and a[field] is not None: require(b[field] == a[field], 'runner environment changed')
    unknown = sorted(set(unknown_before + unknown_after))
    return dict(kind='engine_runner_environment_audit', scope='engine_runner_environment_consistency', status='unknown' if unknown else 'pass',
                reasons=['environment_fields_unavailable'] if unknown else [], unavailable=unknown,
                runtime_verified=False, resource_verified=False, research_results=False)


def audit_reader(reader, receipt):
    require(FILES <= reader.hashes.keys() and FILES <= receipt['artifact_sha256'].keys(), 'incomplete environment capture')
    return audit_environment_pair(reader.document('environment-before.json'), reader.document('environment-after.json'),
                                  reader.rows('ownership.jsonl'), receipt)
