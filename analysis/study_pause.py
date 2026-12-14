"""W2 evidence in replica and conditional producer clock domains."""
from scripts.pause_replay import audit_pause
from scripts.validate_contracts import require


def replay_pair(control, records, binding, workload):
    evidence = audit_pause(control, records)
    require(records[0]['replica_id'] == 'replica-4' and
            records[0]['run_id'] == binding['producer']['run_id'], 'foreign pause')
    require(control[0]['planned_ns'] == 60_000_000_000, 'invalid C onset')
    lo, hi, width = (binding[k] for k in ('conditional_lower_ns', 'conditional_upper_ns',
                                        'conditional_interval_width_ns'))
    require(all(type(v) is int for v in (lo, hi, width)) and hi-lo == width >= 0,
            'invalid conditional binding')
    require(workload['profile'] == 'delay', 'unsupported pause workload')
    begin, end = [item['ack']['applied_ns'] for item in control]
    running = queued = successes = 0
    active = demand = 0
    for event in records[1:-1]:
        if event['start_offset_ns'] is None:
            require(event['outcome'] != 'success', 'success without start')
            continue
        require(event['captured_multiplier'] == 1, 'unexpected multiplier')
        running += int(event['start_offset_ns'] < begin < event['end_offset_ns'])
        queued += int(begin <= event['admit_offset_ns'] < end <= event['start_offset_ns'])
        if event['outcome'] == 'success':
            expected = round(workload[event['work_class']+'_ms'] * 1_000_000)
            observed = evidence['active_service_ns'][event['request_id']]
            require(observed >= expected > 0, 'successful job consumed insufficient active time')
            successes += 1
            active += observed
            demand += expected
    intervals = [[row['send_ns'] - (width+1)//2, row['receive_ns'] + width//2] for row in control]
    return dict(pause=intervals[0], resume=intervals[1], pause_ns=evidence['pause_ns'],
                running_at_pause=running, queued_during_pause=queued,
                successful_services=successes, successful_active_ns=active, successful_demand_ns=demand,
                within_10ms=all(b-a <= 10_000_000 for a, b in intervals), precision_verified=False)


def verify_pause(reader, receipt, config, start, end, mono):
    name = 'service-control.jsonl'
    declared = receipt['artifact_sha256']
    services = reader.document('compose.json')['services']
    require(isinstance(services, dict) and all(isinstance(s, dict) for s in services.values()),
            'invalid Compose service map')
    enabled = {k for k, s in services.items() if '--research-pause' in (s.get('command') or [])}
    if not enabled and name not in reader.hashes and name not in declared:
        return None
    require(enabled == {'replica-4'} and end-start == 180000 and not config['events']
            and config['replicas']['count'] == 4, 'inconsistent C deployment')
    require(all(s['state'] == dict(available=True, service_multiplier=1, fail_probability=0)
                for s in config.get('initial_states', [])), 'unhealthy initial state')
    source = 'producer-monotonic-binding.json' if mono else 'producer-binding.json'
    for key in (name, source, 'boot-observations.jsonl', 'replica-4.stdout', 'compose.json'):
        require(key in declared and declared[key] == reader.hashes[key], 'unbound pause evidence')
    binding = reader.document(source)
    require(binding['warmup_ns'] == start*1_000_000 and binding['producer']['run_id'] == receipt['run_id'],
            'foreign pause clock')
    physical = reader.rows('replica-4.stdout')
    boots = [r for r in reader.rows('boot-observations.jsonl') if r['replica_id'] == 'replica-4']
    require(physical and all(isinstance(r, dict) for r in physical) and boots == physical[:1],
            'changed replica boot')
    return replay_pair(reader.rows(name), physical, binding, config['workload'])
