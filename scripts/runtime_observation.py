"""Independent per-process runtime observation checks; no global validity seal."""
from datetime import datetime,timezone
import re
from scripts.validate_contracts import validate_document,require

def cpu_set(value):
    require(isinstance(value,str) and 0<len(value)<=32768,'invalid CPU list')
    result=set()
    for part in value.split(','):
        require(re.fullmatch(r'[0-9]{1,5}(?:-[0-9]{1,5})?',part),'invalid CPU list syntax')
        bounds=list(map(int,part.split('-'))); first,last=bounds[0],bounds[-1]
        require(0<=first<=last<=65535 and last-first+1<=4096 and len(result)+last-first+1<=4096,'CPU list limit')
        added=set(range(first,last+1)); require(not result & added,'duplicate CPU'); result.update(added)
    return result

def audit_runtime_observation(value,run_id,component,boot_id=None,resources=None):
    validate_document('runtime-observation',value)
    require(type(value['schema_version']) is int and type(value['protocol_version']) is int and value['research_results'] is False,'invalid runtime metadata')
    require(value['run_id']==run_id and value['component']==component and (boot_id is None or value['boot_id']==boot_id),'runtime identity mismatch')
    observed=datetime.fromisoformat(value['observed_utc'].replace('Z','+00:00'))
    require(observed.tzinfo is not None and observed.utcoffset()==timezone.utc.utcoffset(observed),'runtime UTC required')
    require(re.fullmatch(r'go[0-9]+\.[0-9]+\.[0-9]+',value['go_version']),'runtime compiler version syntax')
    groups={'process_rss_bytes':'process_status','process_allowed_cpus':'process_status','cpu_model':'cpuinfo','host_logical_cpus':'cpuinfo',
        'cgroup_version':'cgroup_layout','cgroup_effective_cpus':'cgroup_layout','cgroup_memory_limit_bytes':'cgroup_layout',
        'cgroup_memory_current_bytes':'cgroup_layout','cgroup_cpu_seconds':'cgroup_cpu_stat','cgroup_throttled_seconds':'cgroup_cpu_stat'}
    if value['cgroup_version']=='v1': groups['cgroup_cpu_seconds']='cgroup_layout'
    numeric=['process_cpu_seconds','process_rss_bytes','cgroup_memory_limit_bytes','cgroup_memory_current_bytes','cgroup_cpu_seconds','cgroup_throttled_seconds','host_load','host_ram_bytes','host_logical_cpus']
    fields=numeric+['process_allowed_cpus','cgroup_effective_cpus','cpu_model','kernel','cgroup_version']
    reasons=value['reasons']
    grouped={'process_status':['process_rss_bytes','process_allowed_cpus'],'cpuinfo':['cpu_model','host_logical_cpus'],
        'cgroup_layout':[field for field in fields if field.startswith('cgroup_')],'cgroup_cpu_stat':['cgroup_cpu_seconds','cgroup_throttled_seconds']}
    for group,affected in grouped.items():
        if group in reasons:
            # v1 CPU time is a separate cpuacct file, independent of cpu.stat.
            if group=='cgroup_cpu_stat' and value['cgroup_version']=='v1': affected=['cgroup_throttled_seconds']
            require(all(value[field] is None for field in affected),'contradictory grouped runtime reason')
    for field in fields:
        if value[field] is None:
            require(field in reasons or groups.get(field) in reasons or (field.startswith('cgroup_') and 'cgroup_layout' in reasons),'unexplained unavailable runtime field')
        else:
            require(field not in reasons,'contradictory runtime field reason')
            if field in numeric: require(type(value[field]) in (int,float),'runtime boolean is not measurement')
    for field in ['process_allowed_cpus','cgroup_effective_cpus']:
        if value[field] is not None: cpu_set(value[field])
    require(value['cgroup_version'] in (None,'v1','v2'),'unsupported cgroup observation version')
    unknown=[field for field in fields if value[field] is None]
    if value['goos']!='linux':
        require(reasons.get('platform')=='unsupported','non-Linux platform reason required'); unknown.append('platform')
    if resources is not None:
        expected=cpu_set(resources['cpus'])
        for field in ['process_allowed_cpus','cgroup_effective_cpus']:
            if value[field] is not None: require(cpu_set(value[field])==expected,'effective resource CPU mismatch')
        require(type(resources['memory_mb']) is int and resources['memory_mb']>0 and type(resources['gomaxprocs']) is int and resources['gomaxprocs']>0,'invalid expected resources')
        require(value['gomaxprocs']==resources['gomaxprocs'],'actual GOMAXPROCS mismatch')
        if value['cgroup_memory_limit_bytes'] is not None: require(value['cgroup_memory_limit_bytes']==resources['memory_mb']*(1<<20),'effective resource memory mismatch')
    return dict(kind='per_process_runtime_observation_audit',status='unknown' if unknown else 'pass',run_id=run_id,component=component,
        boot_id=value['boot_id'],unavailable=sorted(set(unknown)),runtime_verified=False,resource_verified=False,research_results=False)
