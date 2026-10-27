"""Actual owned bundle audit and in-memory semantic mutations; raw stays unchanged."""
import copy
import base64
import json
from scripts.runtime_resources import audit_bundle, load_bundle


def check(reader, receipt):
    data = load_bundle(reader,receipt)
    result = audit_bundle(data,receipt)
    assert all(result[name]['status'] in ('pass','unknown') for name in ('runtime','resources','resource_coverage'))
    assert result['research_results'] is result['h1_eligible'] is result['h2_eligible'] is False
    legacy=copy.deepcopy(data)
    for row in legacy['settings']:row.pop('cpu_bandwidth',None)
    legacy_report=audit_bundle(legacy,receipt)
    assert legacy_report['resources']['status']=='unknown'
    assert all(v['cpu_bandwidth']['status']=='unknown' for v in legacy_report['components'].values())
    assert any(r.endswith('.cpu_bandwidth_not_observed') for r in legacy_report['resources']['reasons'])
    for mode in ('cpu_domain','memory_limit','target_config','startup','settings','endpoint','missing_target','origin','warmup','server_api','duration','bandwidth'):
        changed = copy.deepcopy(data)
        if mode == 'cpu_domain':
            for probe in changed['app'][1]:
                value = probe['observation']
                if value is not None:
                    value['host_logical_cpus'] += 1
                    probe['response_bytes_base64'] = base64.b64encode(json.dumps(value).encode()).decode()
        elif mode == 'memory_limit':
            changed['settings'][0]['memory_bytes'] += 1
        elif mode == 'bandwidth':
            changed['settings'][0]['cpu_bandwidth']=dict(nano_cpus=10**9,quota_us=0,period_us=0)
        elif mode == 'target_config':
            changed['config']['resources']['router']['gomaxprocs'] += 1
        elif mode == 'startup':
            changed['startup'][0]['startup']['config_sha256'] = 'f'*64
        elif mode == 'settings':
            changed['settings'][0]['container_id'] = 'f'*64
        elif mode == 'endpoint':
            for probe in changed['engine'][1]: probe['observation']['endpoint_sha256'] = 'f'*64
        elif mode == 'missing_target':
            name = changed['app'][0]['targets'][0]['component']
            changed['app'][0]['targets'] = [t for t in changed['app'][0]['targets'] if t['component']!=name]
            changed['app'][1][:] = [p for p in changed['app'][1] if p['component']!=name]
            changed['app'][2][:] = [p for p in changed['app'][2] if p['component']!=name]
            for ordinal,probe in enumerate(changed['app'][1],1): probe['ordinal'] = ordinal
            changed['app'][3]['probe_count'] = len(changed['app'][1])
            changed['app'][3]['unavailable_count'] = sum(p['observation'] is None for p in changed['app'][1])
        elif mode == 'warmup':
            changed['binding']['warmup_ns'] += 10**9
        elif mode == 'server_api':
            for probe in changed['engine'][1]: probe['observation']['server_api'] = '1.52'
        elif mode == 'duration':
            for probe in changed['engine'][1]: probe['observation']['duration_ns'] = 2**62
        else:
            if changed['clock_origin'] is None: continue
            changed['clock_origin']['launch_offset_ns'] = True
        try:
            audit_bundle(changed,receipt)
        except ValueError:
            pass
        else:
            raise AssertionError('runtime semantic mutation accepted: '+mode)
    return result
