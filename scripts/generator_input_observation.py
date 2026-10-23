"""Validate retained generator copies; commit/source identity remains separate."""
import hashlib
import re

from scripts.validate_contracts import require


def audit_generator_inputs(before,after,payloads,*,clock_source=None):
    require(clock_source in (None,'k6_go_monotonic_spike_v1'),'unknown generator clock source')
    names={'core.mjs','workload.mjs'}
    if clock_source is not None:
        names |= {'monotonic-core.mjs','monotonic-bound-core.mjs','monotonic-bound-workload.mjs'}
    expected={p for name in names for p in ('generator-'+name,'input/load/'+name)}
    require(isinstance(payloads,dict) and set(payloads)==expected,'generator payload set mismatch')
    for value,phase,status in ((before,'before','captured'),(after,'after','unchanged')):
        require(isinstance(value,dict) and set(value)=={'schema_version','protocol_version','kind','phase','status','research_results','files'} and
                type(value['schema_version']) is int and value['schema_version']==1 and
                type(value['protocol_version']) is int and value['protocol_version']==2 and
                value['kind']=='generator_input_snapshot' and value['phase']==phase and value['status']==status and
                value['research_results'] is False and isinstance(value['files'],dict) and set(value['files'])==names,
                'invalid generator input metadata')
        for name,record in value['files'].items():
            require(isinstance(record,dict) and set(record)=={'payload','bytes','sha256'} and
                    record['payload']=='generator-'+name and type(record['bytes']) is int and 0<record['bytes']<=1<<20 and
                    isinstance(record['sha256'],str) and re.fullmatch('[0-9a-f]{64}',record['sha256']), 'invalid script identity')
            for path in (record['payload'],'input/load/'+name):
                raw=payloads[path]
                require(isinstance(raw,bytes) and len(raw)==record['bytes'] and hashlib.sha256(raw).hexdigest()==record['sha256'],
                        'generator consumed/private input mismatch')
    require(before['files']==after['files'],'generator capture changed')
    return dict(status='pass',files=before['files'],source_verified=False,research_results=False)
