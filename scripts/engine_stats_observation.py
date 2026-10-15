"""Closed stats artifact audit; Docker response itself remains an open schema."""
import base64
import binascii
import re
from scripts.artifact_retention import load_document
from scripts.runtime_collection import closed, utc_ns
from scripts.validate_contracts import require


def counter(value, *keys):
    for key in keys:
        if value is None: return None
        require(isinstance(value, dict), 'invalid stats nested object')
        value = value.get(key)
    require(value is None or type(value) is int and 0 <= value < 2**64, 'invalid uint64 stats counter')
    return value


def audit_engine_stats(row):
    closed(row, 'schema_version protocol_version kind run_id project context daemon_id endpoint_sha256 api server_api minimum_api target expected_generation scope request_path sent_utc received_utc verified_utc duration_ns container_before container_after response_bytes_base64 http_status content_type values failure research_results runtime_verified resource_verified')
    require(type(row['schema_version']) is int and row['schema_version']==1 and type(row['protocol_version']) is int and row['protocol_version']==2 and
            row['kind']=='owned_engine_stats' and row['scope']=='container_cgroup' and all(row[k] is False for k in ('research_results','runtime_verified','resource_verified')), 'stats metadata/gates mismatch')
    for field in ('run_id','project','context','daemon_id'):
        require(isinstance(row[field],str) and 0<len(row[field])<=512, 'invalid stats binding')
    require(isinstance(row['endpoint_sha256'],str) and re.fullmatch('[0-9a-f]{64}',row['endpoint_sha256']), 'invalid stats endpoint hash')
    versions=[]
    for field in ('api','server_api','minimum_api'):
        match=re.fullmatch(r'1\.([0-9]{1,3})',row[field]);require(match is not None,'invalid stats API version');versions.append(int(match[1]))
    selected,maximum,minimum=versions
    require(maximum>=minimum and selected==min(51,maximum) and selected>=max(44,minimum), 'unregistered stats API selection')
    target=row['target']; closed(target,'component container_id image_id role')
    require(isinstance(target['container_id'],str) and re.fullmatch('[0-9a-f]{64}',target['container_id']) and
            re.fullmatch('sha256:[0-9a-f]{64}',target['image_id']), 'invalid stats target')
    for field in ('component','role'): require(re.fullmatch('[a-z][a-z0-9_-]{0,63}',target[field]),'invalid stats target name')
    require(type(row['duration_ns']) is int and 0<=row['duration_ns']<2**63,'invalid stats duration')
    verified=utc_ns(row['verified_utc'])
    for snapshot in (row['container_before'],row['container_after']):
        if snapshot is None: continue
        closed(snapshot,'container_id project service run_id role oneoff status running paused restarting restart_policy image_id started_utc finished_utc exit_code restart_count admin_bindings')
        require(snapshot['container_id']==target['container_id'] and snapshot['image_id']==target['image_id'] and snapshot['project']==row['project'] and
                snapshot['run_id']==row['run_id'] and snapshot['service']==target['component'] and snapshot['role']==target['role'] and
                isinstance(snapshot['oneoff'],str) and snapshot['oneoff'].lower()=='false' and snapshot['restart_policy']=='no' and type(snapshot['restart_count']) is int and snapshot['restart_count']==0 and
                snapshot['paused'] is False and snapshot['restarting'] is False and type(snapshot['running']) is bool and
                snapshot['status'] in ('created','running','exited') and snapshot['running']==(snapshot['status']=='running'),'stats ownership mismatch')
        utc_ns(snapshot['started_utc']);utc_ns(snapshot['finished_utc'])
        if row['expected_generation']: require(snapshot['started_utc']==row['expected_generation'],'stats generation mismatch')
    raw=row['response_bytes_base64']
    require(raw is None or isinstance(raw,str) and len(raw)<=87384,'stats body bound')
    try: body=b'' if raw is None else base64.b64decode(raw,validate=True)
    except (ValueError,binascii.Error) as error: raise ValueError('invalid stats base64') from error
    require(len(body)<=65537,'stats body bound')
    expected_path='/v'+row['api']+'/containers/'+target['container_id']+'/stats?stream=false&one-shot=true'
    require(row['request_path'] in ('',expected_path),'unregistered stats request path')
    if row['values'] is None:
        require(row['failure'] in ('not_running','stats_read_failed','generation_transition','generation_stopped'),'unexplained unavailable stats')
        if row['failure']=='generation_transition':
            require(target['component']=='generator' and row['expected_generation']=='' and row['container_after'] is None and
                    row['http_status'] is None and row['content_type'] is None and not body and row['request_path']=='' and row['sent_utc']==row['received_utc']=='', 'invalid generator transition')
        if row['failure']=='generation_stopped':
            before, after = row['container_before'], row['container_after']
            require(target['component']=='generator' and row['expected_generation'] and before is not None and after is not None and before['running'] is True and
                    after['running'] is False and after['status']=='exited' and before['started_utc']==after['started_utc']==row['expected_generation'], 'invalid generator completion transition')
        if row['failure']=='not_running':
            require(row['container_before'] is not None and row['container_before']['running'] is False and row['http_status'] is None and not body,'stopped stats query/fake result')
        return dict(status='unknown',scope='container_cgroup',runtime_verified=False,resource_verified=False,research_results=False)
    require(row['failure'] is None and row['http_status']==200 and isinstance(row['content_type'],str) and row['content_type'].split(';')[0].strip().lower()=='application/json' and
            row['request_path']==expected_path and 0<len(body)<=65536,'stats success contradiction')
    require(utc_ns(row['sent_utc'])<=utc_ns(row['received_utc'])<=verified,'stats HTTP bounds')
    before,after=row['container_before'],row['container_after']
    require(before is not None and after is not None and before['running'] is True and after['running'] is True and row['expected_generation'] and
            before['started_utc']==after['started_utc']==row['expected_generation'],'stats unverified live generation')
    source=load_document(body.decode('utf-8'))
    require(isinstance(source,dict) and source.get('id') in (None,'',target['container_id']) and utc_ns(source.get('read'))>=utc_ns(before['started_utc']) and
            source['read']!='0001-01-01T00:00:00Z','foreign/stale stats source')
    cpu=counter(source,'cpu_stats','cpu_usage','total_usage');throttle=counter(source,'cpu_stats','throttling_data','throttled_time')
    usage=counter(source,'memory_stats','usage');limit=counter(source,'memory_stats','limit')
    if limit==0: limit=None
    expected=dict(response_id=source.get('id') or None,observed_utc=source['read'],cpu_seconds=None if cpu is None else float(cpu)/1e9,
                  throttled_seconds=None if throttle is None else float(throttle)/1e9,memory_usage_bytes=usage,memory_limit_bytes=limit)
    values=row['values'];closed(values,'response_id observed_utc cpu_seconds throttled_seconds memory_usage_bytes memory_limit_bytes reasons')
    for key,value in expected.items():
        actual=values[key]
        require(actual==value and (value is None and actual is None or isinstance(value,str) and type(actual) is str or
                type(value) is int and type(actual) is int or type(value) is float and type(actual) in (int,float)), 'stats raw/projection/type mismatch')
    missing={key:'field_unavailable' for key,value in expected.items() if value is None}
    require(values['reasons']==missing,'stats missing/contradictory reason')
    return dict(status='unknown' if missing else 'pass',scope='container_cgroup',runtime_verified=False,resource_verified=False,research_results=False)
