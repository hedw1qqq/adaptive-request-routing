"""Four balanced direct sub-streams; auxiliary observation, never a frozen C_ref."""
import argparse
import hashlib
from pathlib import Path

from analysis.cohorts import summarize_cohort
from scripts import calibration_direct as cd
from scripts import compose_functional as cf
from scripts.monotonic_direct import CLOCK_SOURCE
from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import validate_document

REPLICAS=tuple(f'replica-{i}' for i in range(1,5))
SOURCES=('load/core.mjs','load/workload.mjs','load/monotonic-core.mjs','load/monotonic-workload.mjs',
    'load/equal-direct-core.mjs','load/equal-direct-workload.mjs','scripts/calibration_direct.py',
    'scripts/calibration_equal.py','scripts/monotonic_direct.py','scripts/replica_observation.py',
    'analysis/cohorts.py','compose.functional.yml')


def targets():
    return dict(kind='four_equal_direct_targets',targets=[dict(replica_id=r,endpoint=f'http://{r}:8080/v1/work') for r in REPLICAS])


def capture_sources(directory):
    entries=[]
    for i,name in enumerate(SOURCES):
        raw=(cf.ROOT/name).read_bytes();snapshot=f'source-{i}.txt'
        (directory/snapshot).write_bytes(raw)
        entries.append(dict(path=name,snapshot=snapshot,sha256=hashlib.sha256(raw).hexdigest()))
    cf.write_json(directory/'adapter-sources.json',dict(scope='adapter_inputs_only_not_full_source_qualification',files=entries))
    return entries


def recheck_sources(entries):
    cf.require(all(hashlib.sha256((cf.ROOT/e['path']).read_bytes()).hexdigest()==e['sha256'] for e in entries),'direct adapter input changed')


def verify_settings(containers,args,*,generator=False):
    expected=set(REPLICAS)|({'generator'} if generator else set())
    seen=set()
    for c in containers:
        service=c['Config']['Labels'].get('com.docker.compose.service')
        cf.require(service in expected and service not in seen,'unexpected/duplicate direct container')
        seen.add(service);is_gen=service=='generator';host=c['HostConfig']
        cpus=args.generator_cpus if is_gen else args.replica_cpus
        quota=args.generator_cpu_quota if is_gen else args.replica_cpu_quota
        gomax=args.generator_gomaxprocs if is_gen else 1
        cf.require(host['CpusetCpus']==cpus and host['Memory']==(2 if is_gen else .5)*(1<<30),'direct resource mismatch')
        cf.require(type(host['NanoCpus']) is int and host['NanoCpus']==quota*10**9 and
            type(host['CpuQuota']) is int and host['CpuQuota'] in (0,-1) and
            type(host['CpuPeriod']) is int and host['CpuPeriod']>=0,'direct bandwidth mismatch')
        cf.require([v for v in c['Config']['Env'] if v.startswith('GOMAXPROCS=')]==[f'GOMAXPROCS={gomax}'],'direct GOMAXPROCS mismatch')
    cf.require(seen==expected,'missing direct container')


def equal_summary(clients,streams,summary,*,run_id,warmup,seconds):
    validate_document('monotonic-generator-summary',summary)
    cf.require(summary['run_id']==run_id and summary['clock_source']==CLOCK_SOURCE,'foreign direct summary')
    cf.require(summary['actual']==summary['terminal']==summary['iterations']==len(clients),'unclosed direct accounting')
    cf.require(set(streams)==set(REPLICAS),'missing/foreign physical stream')
    ids=set();indices=set();groups={r:[] for r in REPLICAS};physical={};audits={}
    for replica,records in streams.items():
        audits[replica]=audit_replica_stream(records,run_id,replica)
        for p in records:
            if p.get('kind')=='replica_lifecycle':continue
            cf.require(p['request_id'] not in physical,'duplicate physical request across targets')
            physical[p['request_id']]=p
    for row in clients:
        validate_document('client-event',row);index=row['work_index'];key=row['request_id']
        cf.require(row['run_id']==run_id and key==f'{run_id}:{index}' and key not in ids and index not in indices,'foreign/duplicate direct client')
        ids.add(key);indices.add(index);target=REPLICAS[index%4];groups[target].append(row)
        cf.require(row['replica_id'] is None or row['replica_id']==target,'misrouted direct response')
        p=physical.get(key)
        if p is not None:cf.require(p['replica_id']==target and p['work_class']==row['work_class'],'misrouted/class-mismatched physical attempt')
        if row['outcome']=='success' or row['error_code'] in ('queue_full','unavailable','upstream_5xx'):
            cf.require(p is not None and p['outcome']==row['outcome'] and row['replica_id']==target,'direct response lacks physical outcome')
    cf.require(set(physical)<=ids,'physical request without client')
    if summary['dropped_iterations']==0:cf.require(indices==set(range(len(clients))),'noncontiguous direct work indices')
    left,right=warmup*10**9,(warmup+seconds)*10**9
    def cohort(rows):
        return summarize_cohort(rows,expected_run_id=run_id,start_ns=left,end_ns=right,
            sent_count=sum(left<=r['send_offset_ns']<right for r in rows),slo_ns=100000000)
    quality=bool(clients) and summary['dropped_iterations']==0 and 0<=summary['planned']-len(clients)<=1 and all(a['physical_complete'] for a in audits.values())
    return dict(measurement=cohort(clients),per_target={r:dict(actual_count=len(groups[r]),physical_audit=audits[r],measurement=cohort(groups[r])) for r in REPLICAS},
        quality_verified=quality,quality_reason=None if quality else 'physical_incomplete_generator_drops_or_pacing_gap',
        observed_physical_terminals=len(physical),clients_without_physical=len(ids-set(physical)),
        native_error_bound_ns=None,provisional_C_ref_rps=None,precision_verified=False,research_results=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rate',type=int,required=True,help='aggregate requests/s, shared equally across four targets')
    p.add_argument('--seconds',type=int,default=10);p.add_argument('--warmup',type=int,default=0)
    p.add_argument('--connection-rate',type=int,help='opt-in first30s of total --warmup 30..110s, then instantaneous step to --rate (legacy max90s)')
    p.add_argument('--vus',type=int,default=32);p.add_argument('--seed',type=int,default=1001)
    p.add_argument('--replica-cpus',default='0-3');p.add_argument('--generator-cpus',default='8-11')
    p.add_argument('--replica-cpu-quota',type=int,default=0);p.add_argument('--generator-cpu-quota',type=int,default=0)
    p.add_argument('--generator-gomaxprocs',type=int,default=4)
    p.add_argument('--target-mode',choices=('replica','fast'),default='replica')
    p.add_argument('--observe-generator',action='store_true')
    p.add_argument('--artifact-budget-mib',type=int,default=256,help='total raw payload cap:256 default or512 explicit opt-in; stdout cap stays128MiB')
    p.add_argument('--monotonic-k6-binary',required=True)
    args=p.parse_args();args.equal_direct=True;args.replica='replica-1'
    cd.run(args)


if __name__=='__main__':main()
