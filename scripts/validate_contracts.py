"""Strict schema and cross-field validation for protocol 2 artifacts."""
import argparse
import json
import math
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def schema_registry():
    resources = []
    for path in (ROOT / 'schemas/v1').glob('*.schema.json'):
        schema = json.loads(path.read_text('utf-8'))
        resources.append((schema['$id'], Resource.from_contents(schema)))
    return Registry().with_resources(resources)


@lru_cache(maxsize=64)
def _schema_document(root, name):
    # Like the reference registry, schemas are fixed within an audit process.
    # Cache only schemas: every record still gets schema and semantic checks.
    return json.loads((root / 'schemas/v1' / f'{name}.schema.json').read_text('utf-8'))


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate key: {key}')
        result[key] = value
    return result


class StrictLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.events.AliasEvent) or getattr(event, 'anchor', None):
            raise ValueError('YAML anchors and aliases forbidden')
        return super().compose_node(parent, index)


def yaml_mapping(loader, node):
    # Merge keys introduce hidden settings; resolved configs must be explicit.
    pairs = []
    for k, v in node.value:
        require(k.tag == 'tag:yaml.org,2002:str', 'YAML string keys required')
        pairs.append((loader.construct_object(k, deep=True), loader.construct_object(v, deep=True)))
    return unique_pairs(pairs)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, yaml_mapping)


def load_document(text, suffix='.json'):
    try:
        if suffix in ('.yml', '.yaml'):
            return yaml.load(text, Loader=StrictLoader)
        return json.loads(text, object_pairs_hook=unique_pairs,
                          parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except yaml.YAMLError as exc:
        raise ValueError(str(exc)) from exc


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite_tree(value):
    if isinstance(value, float):
        require(math.isfinite(value), 'nonfinite number')
    elif isinstance(value, dict):
        for child in value.values():
            finite_tree(child)
    elif isinstance(value, list):
        for child in value:
            finite_tree(child)


def validate_policy(algorithm, variant, policy):
    if algorithm == 'p2c_dae':
        require(policy['tau_fast_ms'] <= policy['tau_slow_ms'], 'fast tau exceeds slow tau')
        require(policy['min_ms'] <= policy['prior_ms'], 'minimum exceeds prior')
        if variant == 'no_age':
            require(policy['beta'] == 0, 'no_age requires beta=0')
        if variant == 'single':
            require(policy['tau_fast_ms'] == policy['tau_slow_ms'], 'single requires equal taus')
    if algorithm == 'p2c_ewma':
        require(policy['min_ms'] <= policy['prior_ms'], 'minimum exceeds prior')
    if variant == 'no_explore':
        require(policy['epsilon'] == 0, 'no_explore requires epsilon=0')
    if algorithm == 'p2c_peak_ewma' and variant != 'with_age':
        require(policy['beta'] == 0, 'plain Peak cannot use beta')


def validate_document(name, document):
    finite_tree(document)
    schema = _schema_document(ROOT, name)
    errors = sorted(Draft202012Validator(schema, registry=schema_registry()).iter_errors(document), key=lambda e: str(e.path))
    if errors:
        raise ValueError('; '.join(f'{list(e.path)}: {e.message}' for e in errors[:8]))
    if name == 'producer-monotonic-reference':
        value = document['path']
        path = PurePosixPath(value) if value.startswith('/') else PureWindowsPath(value)
        require(path.is_absolute() and str(path) == value and
                '..' not in path.parts and not value.startswith('//') and
                not any(c in value+document['descriptor_path'] for c in '\x00\r\n$') and
                document['descriptor_path'] == str(path.parent / 'report.json'), 'noncanonical SDK reference paths')
    elif name == 'config':
        d = document
        validate_policy(d['algorithm'], d['variant'], d['policy'])
        endpoints = d['replicas']['endpoints']
        require(len(endpoints) == d['replicas']['count'], 'endpoint count mismatch')
        require(len({e['id'] for e in endpoints}) == len(endpoints), 'duplicate replica ID')
        require(len({e['url'] for e in endpoints}) == len(endpoints), 'duplicate endpoint')
        if 'initial_states' in d:
            require([s['replica_id'] for s in d['initial_states']] == [e['id'] for e in endpoints], 'initial states must match endpoint order and count')
        for e in endpoints:
            url = urlsplit(e['url'])
            require(url.scheme == 'http' and bool(url.hostname) and not url.username
                    and not url.password and not url.query and not url.fragment
                    and url.path in ('', '/'), 'endpoint must be an HTTP origin without credentials')
        require(d['arrivals']['preallocated_vus'] == d['arrivals']['max_vus'], 'VU settings must be equal')
        require(d['deadlines']['dial_ms'] <= d['deadlines']['router_ms']
                < d['deadlines']['client_ms'], 'deadline ordering')
        require(d['health']['probe_timeout_ms'] < d['health']['probe_interval_ms'], 'probe timeout ordering')
        workload = d['workload']
        if workload['profile'] == 'cpu':
            require(workload['cpu_iterations'] > 0, 'CPU profile requires fixed positive iterations')
        else:
            require(workload['cpu_iterations'] == 0, 'delay profile does not use CPU iterations')
        if workload['distribution'] == 'deterministic':
            require(workload['long_fraction'] == 0 and workload['short_ms'] == workload['mean_service_ms'], 'deterministic demand mismatch')
        else:
            mean = (1-workload['long_fraction'])*workload['short_ms'] + workload['long_fraction']*workload['long_ms']
            require(math.isclose(mean, workload['mean_service_ms'], rel_tol=1e-10), 'mixture mean mismatch')
        previous = -1
        total = sum(s['duration_s'] for s in d['arrivals']['stages'])
        require(all(s['duration_s']*1000 == math.trunc(s['duration_s']*1000)
                    for s in d['arrivals']['stages']), 'stage requires whole milliseconds')
        event_ids = set()
        replica_ids = {e['id'] for e in endpoints}
        for event in d['events']:
            require(event['offset_s'] > previous, 'event times must strictly increase')
            require(event['offset_s'] < total and event['offset_s']*1000 == math.trunc(event['offset_s']*1000), 'event outside measurement or submillisecond')
            require(event['event_id'] not in event_ids, 'duplicate event ID')
            require(set(event['replica_ids']) <= replica_ids and len(set(event['replica_ids'])) == len(event['replica_ids']), 'invalid event replica targets')
            require((event['type'] == 'state') == (event['state'] is not None), 'event state/type mismatch')
            previous = event['offset_s']
            event_ids.add(event['event_id'])
    elif name == 'producer-anchor':
        d = document
        require(d['run_id'].strip(), 'blank producer identity')
        origin, observed = d['scenario_start_unix_ms'], d['observed_unix_ms']
        require(0 <= observed-origin <= 9_007_199_254, 'backward/unsafe producer offsets')
        probes = d['clock_probes']
        require(len(probes) in (0, 3), 'incomplete producer probes')
        previous = 0
        for i, p in enumerate(probes):
            require(p['probe_id'] == f'p{i}' and previous <= p['sent_unix_ms'] <= p['received_unix_ms'] <= origin,
                    'unordered/duplicate producer probes')
            require(observed-p['sent_unix_ms'] <= 9_007_199_254, 'unsafe probe span')
            previous = p['received_unix_ms']
    elif name == 'producer-monotonic-bound-anchor':
        d = document
        require(d['run_id'].strip() and d['scenario_start_ns'] <= d['observed_ns'], 'invalid monotonic source')
        previous = 0
        for i, p in enumerate(d['clock_probes']):
            require(p['probe_id'] == f'p{i}' and previous <= p['sent_source_ns'] <= p['received_source_ns'] <= d['scenario_start_ns'],
                    'unordered monotonic source probes')
            previous = p['received_source_ns']
    elif name == 'producer-monotonic-binding':
        d = document
        source = validate_document('producer-monotonic-bound-anchor', d['producer'])
        lower = 0
        upper = d['host_receipt_offset_ns'] - (source['observed_ns'] - source['scenario_start_ns'])
        previous = 0
        for i, (host, p) in enumerate(zip(d['host_probes'], source['clock_probes'])):
            require(host['probe_id'] == p['probe_id'] == f'p{i}' and host['sent_source_ns'] == p['sent_source_ns'], 'monotonic probe ownership mismatch')
            require(previous <= host['received_offset_ns'] <= host['sending_offset_ns'] <= d['host_receipt_offset_ns'], 'monotonic host order mismatch')
            previous = host['sending_offset_ns']
            lower = max(lower, host['sending_offset_ns'] + source['scenario_start_ns'] - p['received_source_ns'])
            upper = min(upper, host['received_offset_ns'] + source['scenario_start_ns'] - p['sent_source_ns'])
        require(lower <= upper and d['conditional_lower_ns'] == lower and d['conditional_upper_ns'] == upper and
                d['conditional_interval_width_ns'] == upper-lower, 'monotonic conditional projection mismatch')
        require(d['host_receipt_offset_ns'] + d['warmup_ns'] <= 2**53-1, 'unsafe monotonic phase offsets')
        def utc_ns(value):
            match = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z', value)
            require(match is not None, 'monotonic binding requires RFC3339 UTC Z')
            delta = datetime.fromisoformat(match[1]) - datetime(1970, 1, 1)
            return (delta.days*86400 + delta.seconds)*10**9 + int((match[2] or '').ljust(9, '0'))
        launch = utc_ns(d['host_launch_utc'])
        utc_ns(d['host_receipt_utc'])  # Descriptive wall UTC; never infer monotonic receipt from it.
        origin = launch + lower + (upper-lower)//2
        require(utc_ns(d['estimated_scenario_origin_utc']) == origin and
                utc_ns(d['estimated_measurement_origin_utc']) == origin+d['warmup_ns'], 'monotonic origin projection mismatch')
    elif name == 'producer-binding':
        d = document
        validate_document('producer-anchor', d['producer'])
        require(len(d['producer']['clock_probes']) == 3, 'passive origin cannot bind clocks')
        lower, upper = 0, d['host_receipt_offset_ns']
        source = d['producer']
        upper = min(upper, d['host_receipt_offset_ns'] + 2_000_000 -
                    (source['observed_unix_ms']-source['scenario_start_unix_ms'])*1_000_000)
        for i, (host, p) in enumerate(zip(d['host_probes'], source['clock_probes'])):
            require(host['probe_id'] == p['probe_id'] == f'p{i}' and host['sent_unix_ms'] == p['sent_unix_ms'], 'probe ownership mismatch')
            require(host['received_offset_ns'] <= host['sending_offset_ns'] <= d['host_receipt_offset_ns'], 'host probe order mismatch')
            lower = max(lower, host['sending_offset_ns'] + (source['scenario_start_unix_ms']-p['received_unix_ms'])*1_000_000-2_000_000)
            upper = min(upper, host['received_offset_ns'] + (source['scenario_start_unix_ms']-p['sent_unix_ms'])*1_000_000+2_000_000)
        require(lower <= upper and d['conditional_lower_ns'] == lower and d['conditional_upper_ns'] == upper and
                d['conditional_interval_width_ns'] == upper-lower, 'conditional clock projection mismatch')
        require(d['host_receipt_offset_ns']+d['warmup_ns'] <= 9_007_199_254_740_991, 'unsafe phase offsets')
        for k in ('host_launch_utc', 'host_receipt_utc', 'estimated_scenario_origin_utc', 'estimated_measurement_origin_utc'):
            value = d[k]
            require(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})', value), 'binding requires RFC3339 UTC')
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            require(parsed.year >= 1 and parsed.utcoffset() == timedelta(0), 'invalid binding UTC')
        # UTC values are diagnostic; wall steps never replace monotonic arithmetic.
    elif name == 'replica-lifecycle':
        d = document
        require(d['run_id'].strip() and d['replica_id'].strip(), 'blank lifecycle identity')
        require(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})', d['origin_utc']), 'lifecycle requires RFC3339 UTC')
        parsed = datetime.fromisoformat(d['origin_utc'].replace('Z', '+00:00'))
        require(parsed.year >= 1 and parsed.utcoffset() == timedelta(0), 'invalid lifecycle origin')
    elif name == 'replica-event':
        d = document
        require(d['admit_offset_ns'] <= d['end_offset_ns'], 'backward replica terminal')
        start = d['start_offset_ns']
        if start is None:
            require(all(d[k] is None for k in ('queue_duration_ns', 'service_duration_ns', 'captured_multiplier')), 'absent replica stage mismatch')
        else:
            require(d['admit_offset_ns'] <= start <= d['end_offset_ns'] and
                    d['queue_duration_ns'] == start-d['admit_offset_ns'] and
                    d['service_duration_ns'] == d['end_offset_ns']-start and d['captured_multiplier'] is not None,
                    'replica stage duration mismatch')
    elif name == 'timeline':
        d = document
        require(all(d[k].strip() for k in ('run_id', 'event_id', 'target')), 'blank control identity')
        for key in ('origin_utc', 'sent_utc', 'ack_utc', 'reported_applied_utc'):
            value = d[key]
            if value is not None:
                require(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})', value), 'timeline requires RFC3339 UTC')
                try:
                    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
                except ValueError as exc:
                    raise ValueError('invalid timeline timestamp') from exc
                require(parsed.utcoffset() == timedelta(0), 'timeline timestamp must be UTC')
        if d['outcome'] == 'applied':
            require(d['actual_lower_offset_ns'] <= d['actual_upper_offset_ns'], 'reversed application bounds')
        # JSON schema enforces attempt/ACK/outcome/state/report nullability.
        # Server timestamps are not compared with the host's unsynchronized UTC.
    elif name == 'job-resolution':
        d = document
        c, j, p, load = d['config'], d['job'], d['plan'], d['load_plan']
        validate_document('config', c)
        validate_document('load-plan', load)
        require(all(c[k] == j[k] for k in ('scenario', 'algorithm', 'variant', 'seeds')), 'job/config binding mismatch')
        require(c['workload']['profile'] == j['profile'] == load['profile'], 'profile binding mismatch')
        require(c['observations']['seed'] == j['block'] + 400000 and load['workload_seed'] == str(c['seeds']['workload']), 'seed binding mismatch')
        require(d['measurement_start_offset_ms'] == p['warmup_seconds'] * 1000, 'warmup binding mismatch')
        require(d['measurement_end_offset_ms'] - d['measurement_start_offset_ms'] == j['measurement_seconds'] * 1000
                == sum(s['duration_s'] for s in c['arrivals']['stages']) * 1000, 'measurement binding mismatch')
        require(sum(s['duration_ms'] for s in load['stages']) == d['measurement_end_offset_ms'], 'load duration binding mismatch')
        rates = p['e09_rates']
        require(all(a < b for a, b in zip(rates, rates[1:])), 'E09 rates must increase')
        require((j['scenario'] == 'E09') == (j['e09_alpha'] is not None), 'E09 alpha nullability mismatch')
        if j['e09_alpha'] is not None:
            require(j['e09_alpha'] in rates, 'selected alpha missing from plan')
        if not p['preliminary'] and p['e09_source'] is None:
            require(rates == [.8, 1, 1.2], 'nondefault registered rates need source')
    elif name in ('plan-registration', 'e09-pilot-selection'):
        rates = document['e09_rates']
        require(all(a < b for a, b in zip(rates, rates[1:])), 'E09 rates must be strictly increasing')
        references = document['inputs'] if name == 'e09-pilot-selection' else ([document['e09_source']] if document['e09_source'] else [])
        paths = [r['path'] for r in references]
        require(len(set(paths)) == len(paths), 'duplicate pilot input')
        for path in paths:
            require('\\' not in path and not path.startswith('/') and ':' not in path
                    and all(part not in ('', '.', '..') for part in path.split('/')), 'unsafe artifact path')
        # Filesystem/hash checks are performed by Go LoadRegistration, not schema validation.
    elif name == 'routing-config':
        key = {'p2c_ewma':'ewma','p2c_peak_ewma':'peak','p2c_dae':'dae'}.get(document['policy_id'])
        validate_policy(document['policy_id'], document['variant'], document.get(key, {}))
    elif name == 'load-plan':
        d = document
        require(d['run_id'].strip() != '', 'empty load run ID')
        require(int(d['workload_seed']) < 2**64, 'unsafe workload seed')
        require(d['preallocated_vus'] == d['max_vus'], 'fixed VUs required')
        require(d['graceful_stop_ms'] >= d['client_deadline_ms'], 'insufficient graceful stop')
        duration = sum(s['duration_ms'] for s in d['stages'])
        require(duration > 0 and (duration + d['graceful_stop_ms'])*1_000_000 <= 2**53-1, 'unsafe duration extent')
        area, rate = 0., d['start_rate_rps']
        for s in d['stages']:
            area += (rate + s['target_rate_rps'])*.5*s['duration_ms']/1000
            rate = s['target_rate_rps']
        require(area >= 1 and d['index_offset'] + math.floor(area) + 1 <= 2**53-1, 'unsafe index extent or empty plan')
    elif name == 'client-event':
        d = document
        require(d['duration_ns'] == d['full_call_duration_ns'], 'duration alias mismatch')
        require(d['terminal_offset_ns'] >= d['send_offset_ns'], 'negative client interval')
        require(d['terminal_offset_ns']-d['send_offset_ns'] == d['duration_ns'], 'client interval mismatch')
        ms, ns = d['native_http_duration_ms'], d['native_http_duration_ns']
        require((ms is None) == (ns is None), 'native nullability mismatch')
        if ms is not None:
            require(math.floor(ms*1_000_000+.5) == ns, 'native conversion mismatch')
            require(d['timing_null_reason'] is None, 'valid native timing with null reason')
        else:
            require(d['timing_null_reason'] is not None, 'missing native timing needs reason')
    elif name == 'manifest':
        d = document
        p = d['phases']
        require(p['warmup_start_ns'] <= p['measurement_start_ns'] < p['measurement_end_ns'] <= p['drain_end_ns'], 'invalid phase bounds')
        if d['status'] == 'valid':
            require(not d['dirty'] and d['end_utc'] is not None, 'valid run cannot be dirty/incomplete')
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('schema')
    parser.add_argument('file', type=Path)
    args = parser.parse_args()
    try:
        validate_document(args.schema, load_document(args.file.read_text('utf-8'), args.file.suffix))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f'invalid: {exc}\n')
    print(f'valid {args.schema}: {args.file}')


if __name__ == '__main__':
    main()
