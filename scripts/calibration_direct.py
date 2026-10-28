"""Bounded direct k6 -> one replica observation; never a frozen C_ref or H2 proof."""
import argparse
import hashlib
import json
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path

from analysis.cohorts import summarize_cohort,_quantiles
from scripts import compose_functional as cf
from scripts.artifact_retention import source_file, stream_hash
from scripts.replica_observation import audit_replica_stream
from scripts.validate_contracts import validate_document


def cpu_set(value):
    cf.require(isinstance(value,str) and re.fullmatch(r'\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*',value),'invalid guest CPU set')
    result=set()
    for part in value.split(','):
        ends=[int(x) for x in part.split('-')];left,right=ends[0],ends[-1]
        cf.require(0<=left<=right<1024,'CPU set range')
        values=set(range(left,right+1));cf.require(not result&values,'duplicate CPU');result|=values
    return result


def build_load_schedule(rate,seconds,warmup,connection_rate=None):
    cf.require(type(rate) is int and 1<=rate<=4000,'invalid rate')
    cf.require(type(seconds) is int and 10<=seconds<=120,'invalid measurement duration')
    cf.require(type(warmup) is int and 0<=warmup<=(90 if connection_rate is None else 110),'invalid warmup duration')
    if connection_rate is None:
        stages=[dict(duration_ms=(warmup+seconds)*1000,target_rate_rps=rate)]
        start,budget=rate,100000
    else:
        cf.require(type(connection_rate) is int and 1<=connection_rate<=rate and warmup>=30,'invalid connection warmup rate/phases')
        start,budget=connection_rate,200000
        stages=[dict(duration_ms=30000,target_rate_rps=connection_rate)]
        if connection_rate!=rate:stages.append(dict(duration_ms=0,target_rate_rps=rate))
        stages.append(dict(duration_ms=(warmup-30+seconds)*1000,target_rate_rps=rate))
    cf.require(sum(s['duration_ms']*s['target_rate_rps'] for s in stages)<=budget*1000,'direct probe exceeds event budget')
    return dict(start_rate_rps=start,stages=stages)


def validate_inputs(replica,rate,seconds,warmup,vus,seed,replica_cpus,generator_cpus,ncpu,*,target_mode='replica',observe_generator=False,generator_cpu_quota=2,allow_unlimited_cpu=False,connection_rate=None):
    cf.require(target_mode in ('replica','fast'),'invalid target mode')
    cf.require(type(observe_generator) is bool,'invalid observer option')
    cf.require(replica in ('replica-1','replica-2','replica-3','replica-4'),'invalid replica')
    build_load_schedule(rate,seconds,warmup,connection_rate)
    cf.require(type(vus) is int and 1<=vus<=2048,'invalid VU bound')
    cf.require(type(seed) is int and 0<=seed<2**64,'invalid seed')
    a,b=cpu_set(replica_cpus),cpu_set(generator_cpus)
    cf.require(type(allow_unlimited_cpu) is bool,'invalid CPU limit mode')
    cf.require(type(generator_cpu_quota) is int and (0 if allow_unlimited_cpu else 1)<=generator_cpu_quota<=min(4,len(b)),'invalid generator CPU quota')
    cf.require(type(ncpu) is int and ncpu>0 and max(a|b)<ncpu,'guest CPU unavailable')
    cf.require(not a&b,'replica/generator guest CPU sets overlap')


def direct_summary(clients,records,summary,*,run_id,replica,warmup,seconds,include_spans=False,clock_source='date_now_wall'):
    cf.require(type(include_spans) is bool,'invalid span option')
    cf.require(clock_source in ('date_now_wall','k6_go_monotonic_spike_v1'),'unsupported direct clock source')
    validate_document('generator-summary' if clock_source=='date_now_wall' else 'monotonic-generator-summary',summary)
    cf.require(summary['run_id']==run_id,'foreign generator summary')
    cf.require(summary['actual']==summary['terminal']==summary['iterations']==len(clients),'unclosed client accounting')
    physical=audit_replica_stream(records,run_id,replica)
    terminals={r['request_id']:r for r in records if r.get('kind')!='replica_lifecycle'}
    ids={r['request_id'] for r in clients}
    cf.require(set(terminals)<=ids,'physical request without client')
    for row in clients:
        validate_document('client-event',row)
        cf.require(row['run_id']==run_id,'foreign client')
        p=terminals.get(row['request_id'])
        if p is not None:cf.require(p['work_class']==row['work_class'],'direct physical/client class mismatch')
        if row['error_code'] in ('queue_full','unavailable','upstream_5xx'):
            cf.require(p is not None and p['outcome']==row['error_code'] and row['replica_id']==replica,
                'server rejection lacks matching direct physical attempt')
        if row['outcome']=='success':
            cf.require(p is not None and p['outcome']=='success' and row['replica_id']==replica,'successful client lacks successful direct attempt')
    left,right=warmup*10**9,(warmup+seconds)*10**9
    cohort=summarize_cohort(clients,expected_run_id=run_id,start_ns=left,end_ns=right,
        sent_count=sum(left<=r['send_offset_ns']<right for r in clients),slo_ns=100000000)
    selected={r['request_id'] for r in clients if left<=r['send_offset_ns']<right}
    started=[r for key,r in terminals.items() if key in selected and r['start_offset_ns'] is not None]
    reason=None if physical['physical_complete'] else 'physical_completeness_unverified'
    quality=physical['physical_complete'] and summary['dropped_iterations']==0 and 0<=summary['planned']-summary['actual']<=1
    result=dict(physical_audit=physical,measurement=cohort,quality_verified=quality,
        quality_reason=None if quality else 'physical_incomplete_generator_drops_or_pacing_gap',
        observed_physical_terminals=len(terminals),clients_without_physical=len(ids-set(terminals)),
        native_error_bound_ns=None,provisional_C_ref_rps=None,precision_verified=False,research_results=False)
    if include_spans:result.update(
        replica_queue=_quantiles([r['queue_duration_ns'] for r in started],'replica_local_queue_duration_ns',reason),
        replica_service=_quantiles([r['service_duration_ns'] for r in started],'replica_local_service_duration_ns',reason))
    return result


def capture(args,env,directory,name,timeout):
    try:
        result=subprocess.run(args,cwd=cf.ROOT,env=env,capture_output=True,timeout=timeout,check=False)
    except subprocess.TimeoutExpired as error:
        (directory/(name+'.stdout')).write_bytes(error.stdout or b'')
        (directory/(name+'.stderr')).write_bytes(error.stderr or b'')
        raise
    (directory/(name+'.stdout')).write_bytes(result.stdout)
    (directory/(name+'.stderr')).write_bytes(result.stderr)
    cf.require(result.returncode==0,f'{name} exit {result.returncode}; original streams retained')
    cf.require(len(result.stdout)<=128<<20 and len(result.stderr)<=4<<20,'captured output exceeds bound')
    return result.stdout


def capture_generator(args,env,directory,name,timeout,*,observe):
    if not observe:return capture(args,env,directory,'k6',timeout)
    stop=threading.Event();failures=[]
    def sample():
        try:
            with (directory/'generator-docker-stats.jsonl').open('x',encoding='utf-8') as stream:
                for sequence in range(256):
                    if stop.is_set():break
                    begin=time.monotonic_ns()
                    try:
                        result=subprocess.run(['docker','stats','--no-stream','--no-trunc','--format','{{json .}}',name],
                            cwd=cf.ROOT,env=env,capture_output=True,timeout=4,check=False)
                        oversized=len(result.stdout)>16384 or len(result.stderr)>4096
                        record=dict(returncode=result.returncode,stdout=result.stdout[:16384].decode('utf-8',errors='replace'),
                            stderr=result.stderr[:4096].decode('utf-8',errors='replace'),truncated=oversized,
                            status='observed' if result.returncode==0 and not oversized else 'unavailable')
                    except subprocess.TimeoutExpired:
                        record=dict(status='unavailable',reason='docker_stats_timeout')
                    record.update(kind='supplementary_docker_stats',sequence=sequence,generator_name=name,
                        observer_start_monotonic_ns=begin,observer_end_monotonic_ns=time.monotonic_ns(),
                        research_results=False,resource_verified=False,memory_interpretation='Docker cgroup working set; not process RSS')
                    stream.write(json.dumps(record,allow_nan=False)+'\n');stream.flush()
                    if stop.wait(1):break
        except Exception as error:failures.append(type(error).__name__+': '+str(error))
    worker=threading.Thread(target=sample,name='direct-generator-stats')
    worker.start();error=None;raw=None
    try:raw=capture(args,env,directory,'k6',timeout)
    except BaseException as caught:error=caught
    finally:
        # The in-flight CLI has its own four-second timeout. Do not publish a
        # manifest while an observer could still append to the captured files.
        stop.set();worker.join()
        if failures:
            cf.write_json(directory/'generator-observer-errors.json',dict(errors=failures,research_results=False))
            if error is None:error=RuntimeError('; '.join(failures))
    if error is not None:raise error
    return raw


def replica_command(replica,run_id,seed,mode):
    cf.require(mode in ('replica','fast'),'invalid target mode')
    demand='1ns' if mode=='fast' else '10ms'
    return ['--listen=0.0.0.0:8080','--admin-listen=0.0.0.0:9081',f'--id={replica}',f'--run-id={run_id}',
        '--workers=4','--queue=64','--profile=delay','--distribution=deterministic',
        '--mean='+demand,'--short='+demand,'--long='+demand,'--long-fraction=0','--response-bytes=256',
        f'--workload-seed={seed}','--fault-seed=201001']


def projection(container):
    return dict(container_id=container['Id'],image_id=container['Image'],state=container['State'],
        labels=container['Config']['Labels'],command=container['Config']['Cmd'],entrypoint=container['Config']['Entrypoint'],
        host_config={key:container['HostConfig'][key] for key in ('NanoCpus','CpuQuota','CpuPeriod','CpusetCpus','Memory','ReadonlyRootfs')},
        gomaxprocs=[v for v in container['Config'].get('Env',[]) if v.startswith('GOMAXPROCS=')])


def artifact_budget_bytes(value):
    cf.require(type(value) is int and value in (256,512),'artifact budget must be256 or512MiB')
    return value<<20


def write_manifest(directory,*,max_bytes=256<<20):
    cf.require(type(max_bytes) is int and 1<=max_bytes<=512<<20,'invalid manifest byte bound')
    entries=[];total=0
    for path in sorted(directory.iterdir()):
        cf.require(path.is_file() and len(entries)<64,'unexpected calibration output')
        with source_file(path) as stream:size,sha=stream_hash(stream,path.name,max_bytes-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=sha))
    cf.write_json(directory/'manifest.json',dict(kind='direct_calibration_file_manifest',schema_version=1,
        research_results=False,independent_backup=False,files=entries,total_bytes=total,max_payload_bytes=max_bytes))
    rows=[f"{e['sha256']}  {e['path']}\n" for e in entries]
    rows.append(hashlib.sha256((directory/'manifest.json').read_bytes()).hexdigest()+'  manifest.json\n')
    with (directory/'SHA256SUMS').open('x',encoding='utf-8',newline='\n') as stream:stream.write(''.join(rows))


def finalize_report(directory,report,*,max_bytes=256<<20):
    for name in ('manifest.json','SHA256SUMS'):
        path=directory/name
        if path.exists() or path.is_symlink():raise FileExistsError(path)
    cf.write_json(directory/'report.json',report)
    try:write_manifest(directory,max_bytes=max_bytes)
    except BaseException as caught:
        # Only this invocation's unsealed report is replaced. Raw streams stay immutable.
        reason=type(caught).__name__+': '+str(caught)
        report.update(status='failed',quality_verified=False,quality_reason='artifact_finalization_failed',retention_error=reason)
        report['failure_reason']=report.get('failure_reason') or reason
        try:
            candidate=directory/('failed-report-'+uuid.uuid4().hex+'.tmp')
            cf.write_json(candidate,report);candidate.replace(directory/'report.json')
        except BaseException as diagnostic_error:
            raise BaseExceptionGroup('manifest and failure-report errors',[caught,diagnostic_error])
        raise


def run(args):
    artifact_budget_mib=getattr(args,'artifact_budget_mib',256)
    artifact_budget=artifact_budget_bytes(artifact_budget_mib)
    mode=getattr(args,'target_mode','replica');observe=getattr(args,'observe_generator',False)
    generator_quota=getattr(args,'generator_cpu_quota',2)
    equal=getattr(args,'equal_direct',False)
    connection_rate=getattr(args,'connection_rate',None)
    cf.require(type(equal) is bool,'invalid equal direct mode')
    replica_quota=getattr(args,'replica_cpu_quota',1)
    cf.require(type(replica_quota) is int and 0<=replica_quota<=len(cpu_set(args.replica_cpus)),'invalid replica CPU quota')
    if equal:
        from scripts import calibration_equal as ce
        cf.require(bool(getattr(args,'monotonic_k6_binary',None)),'equal direct requires monotonic SDK')
        cf.require(type(args.generator_gomaxprocs) is int and 1<=args.generator_gomaxprocs<=len(cpu_set(args.generator_cpus)),'invalid generator GOMAXPROCS')
    producer=None
    if getattr(args,'monotonic_k6_binary',None):
        from scripts import monotonic_direct
        producer=monotonic_direct.descriptor(args.monotonic_k6_binary)
    info=json.loads(cf.command(['docker','info','--format','{{json .}}']).stdout)
    validate_inputs(args.replica,args.rate,args.seconds,args.warmup,args.vus,args.seed,args.replica_cpus,args.generator_cpus,info['NCPU'],
        target_mode=mode,observe_generator=observe,generator_cpu_quota=generator_quota,allow_unlimited_cpu=True,connection_rate=connection_rate)
    env,lock=cf.image_environment()
    nonce=uuid.uuid4().hex[:12];project='arr-functional-'+nonce;run_id='calibration_direct_'+nonce
    parent=cf.ROOT/'experiment-data'/'calibration';parent.mkdir(parents=True,exist_ok=True)
    directory=parent/run_id;directory.mkdir(mode=0o755)
    env.update(ARR_ARTIFACT_DIR=str(directory),ARR_BUILD_ID='fixture',ARR_RUN_ID=run_id,ARR_POLICY='round_robin',ARR_VARIANT='default')
    replica=args.replica
    replicas=ce.REPLICAS if equal else (replica,)
    report=dict(kind='direct_replica_calibration_observation',schema_version=1,protocol_version=2,
        purpose='limited_generator_probe' if mode=='fast' else 'limited_calibration_probe',target_mode=mode,
        generator_headroom_verified=False,run_id=run_id,status='failed',failure_reason='not_completed',cleanup_verified=False,
        research_results=False,source_verified=False,resource_isolation_verified=False,precision_verified=False,independent_backup=False)
    if producer:report.update(clock_source=producer['clock_source'],producer_reference=producer)
    sources=None
    if equal:
        report.update(kind='equal_direct_calibration_observation',target_assignment='global_work_index_modulo_four')
        cf.write_json(directory/'equal-targets.json',ce.targets())
        sources=ce.capture_sources(directory)
    cf.write_json(directory/'inputs.json',vars(args)|dict(target_mode=mode,observe_generator=observe,generator_cpu_quota=generator_quota,artifact_budget_mib=artifact_budget_mib))
    cf.write_json(directory/'environment.json',{key:info.get(key) for key in ('ID','ServerVersion','OSType','Architecture','KernelVersion','NCPU','MemTotal','CgroupDriver','CgroupVersion')})
    cf.write_json(directory/'owner.json',dict(project=project,run_id=run_id,kind=report['kind'],research_results=False,environment=cf.captured_environment(env),images=lock,
        observed_commit=cf.command(['git','rev-parse','HEAD']).stdout.decode().strip(),observed_git_status=cf.command(['git','status','--porcelain']).stdout.decode()))
    plan=json.loads((cf.ROOT/'load/functional-plan.json').read_text(encoding='utf-8'))
    plan.update(run_id=run_id,endpoint=f'http://{replica}:8080/v1/work',workload_seed=str(args.seed),
        **build_load_schedule(args.rate,args.seconds,args.warmup,connection_rate),preallocated_vus=args.vus,max_vus=args.vus,
        client_deadline_ms=2500,graceful_stop_ms=5000)
    validate_document('load-plan',plan);cf.write_json(directory/'load-plan.json',plan)
    override={'services':{replica:dict(cpuset=args.replica_cpus,cpus=1,mem_limit='512m',environment={'GOMAXPROCS':'1'},
        command=replica_command(replica,run_id,args.seed,mode)),
        'generator':dict(cpuset=args.generator_cpus,cpus=generator_quota,mem_limit='2g')}}
    for target in replicas:
        override['services'][target]=dict(cpuset=args.replica_cpus,cpus=replica_quota,mem_limit='512m',environment={'GOMAXPROCS':'1'},
            command=replica_command(target,run_id,args.seed,mode))
    if producer:
        override['services']['generator'].update(monotonic_direct.generator_override(producer))
        cf.write_json(directory/'producer-reference.json',producer)
    if equal:
        g=override['services']['generator'];g['environment'].update(ARR_EQUAL_DIRECT='1',ARR_EQUAL_TARGETS='/data/equal-targets.json',GOMAXPROCS=str(args.generator_gomaxprocs))
        g['command'][-1]='/work/load/equal-direct-workload.mjs'
    cf.write_json(directory/'override.json',override)
    base=cf.compose_args(project)+['-f',str(directory/'override.json')]
    error=None;owned=False;clients=summary=None
    try:
        cf.require(not cf.inspect_project(project),'project already exists')
        owned=True
        capture(base+['config','--format','json'],env,directory,'compose-resolved',30)
        capture(base+['up','-d','--no-build',*replicas],env,directory,'start',90)
        admins={}
        for target in replicas:
            binding=cf.command(base+['port',target,'9081'],env).stdout.decode().strip()
            cf.require(re.fullmatch(r'127\.0\.0\.1:\d+',binding),'unsafe admin binding')
            admins[target]='http://'+binding;cf.wait_http(admins[target]+'/readyz',30)
        before={target:cf.get_json(admin+'/admin/v1/runtime') for target,admin in admins.items()}
        cf.write_json(directory/'runtime-before.json',before if equal else before[replica])
        settings=cf.inspect_project(project)
        if equal:ce.verify_settings(settings,args)
        cf.write_json(directory/'settings-before.json',[projection(c) for c in settings])
        raw=capture_generator(base+['run','--no-deps','--name',project+'-generator','generator'],env,directory,project+'-generator',
            args.warmup+args.seconds+45,observe=observe)
        if producer:
            clients,summary,anchor=monotonic_direct.parse_stream(raw)
            cf.require(anchor['run_id']==run_id,'foreign monotonic anchor')
            cf.write_json(directory/'producer-monotonic-origin.json',anchor)
        else:clients,summary=cf.parse_generator_output(raw)
        with (directory/'client-events.jsonl').open('x',encoding='utf-8') as stream:
            for row in clients:stream.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
        cf.write_json(directory/'generator-summary.json',summary)
        after={target:cf.get_json(admin+'/admin/v1/runtime') for target,admin in admins.items()}
        cf.write_json(directory/'runtime-after.json',after if equal else after[replica])
        settings=cf.inspect_project(project)
        if equal:ce.verify_settings(settings,args,generator=True)
        cf.write_json(directory/'settings-after.json',[projection(c) for c in settings])
    except BaseException as caught:error=caught
    finally:
        if producer:
            try:monotonic_direct.recheck(producer)
            except BaseException as caught:
                report['producer_reference_error']=str(caught)
                if error is None:error=caught
        try:
            containers=[c for c in cf.inspect_project(project) if c['Config']['Labels'].get('com.docker.compose.service') in replicas] if owned else []
            if owned and error is None:cf.require(len(containers)==len(replicas),'missing replica at collection')
            if containers:
                capture(base+['stop','--timeout','10',*replicas],env,directory,'stop',30)
                containers=[c for c in cf.inspect_project(project) if c['Config']['Labels'].get('com.docker.compose.service') in replicas]
                if error is None:cf.require(len(containers)==len(replicas),'missing replica after drain')
                cf.require(all(c['State']['ExitCode']==0 for c in containers),'replica did not drain')
                streams={}
                for c in containers:
                    target=c['Config']['Labels']['com.docker.compose.service']
                    raw=capture(['docker','logs',c['Id']],env,directory,target if equal else 'replica',30)
                    streams[target]=[json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
                if clients is not None and error is None:
                    options=dict(run_id=run_id,replica=replica,warmup=args.warmup,seconds=args.seconds,include_spans=mode=='fast')
                    if producer:options['clock_source']=producer['clock_source']
                    if equal:report.update(ce.equal_summary(clients,streams,summary,run_id=run_id,warmup=args.warmup,seconds=args.seconds))
                    else:report.update(direct_summary(clients,streams[replica],summary,**options))
                    report.update(status='observed',failure_reason=None)
        except BaseException as caught:
            report['collection_error']=str(caught)
            if error is None:error=caught
        try:
            if owned:
                cf.cleanup(project,env);report['cleanup_verified']=True
        except BaseException as caught:
            report['cleanup_error']=str(caught)
            if error is None:error=caught
        if producer:
            try:monotonic_direct.recheck(producer)
            except BaseException as caught:
                report['producer_reference_error']=str(caught)
                if error is None:error=caught
        if equal:
            try:ce.recheck_sources(sources)
            except BaseException as caught:
                report['adapter_source_error']=str(caught)
                if error is None:error=caught
        if error is not None:report.update(status='failed',failure_reason=type(error).__name__+': '+str(error))
        try:finalize_report(directory,report,max_bytes=artifact_budget)
        except BaseException as caught:
            if error is not None:raise BaseExceptionGroup('execution and finalization errors',[error,caught])
            raise
    print(json.dumps(dict(output=str(directory),status=report['status'],quality_verified=report.get('quality_verified'),research_results=False)))
    if error is not None:raise error
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replica',default='replica-1');parser.add_argument('--rate',type=int,required=True)
    parser.add_argument('--seconds',type=int,default=20);parser.add_argument('--warmup',type=int,default=10)
    parser.add_argument('--connection-rate',type=int,help='opt-in first30s warmup at this rate, then step to --rate; total --warmup 30..110s (legacy max90s)')
    parser.add_argument('--vus',type=int,default=32);parser.add_argument('--seed',type=int,default=1001)
    parser.add_argument('--replica-cpus',default='0');parser.add_argument('--generator-cpus',default='8-11')
    parser.add_argument('--target-mode',choices=('replica','fast'),default='replica')
    parser.add_argument('--observe-generator',action='store_true')
    parser.add_argument('--artifact-budget-mib',type=int,default=256,help='total raw payload cap:256 default or512 explicit opt-in; stdout cap stays128MiB')
    parser.add_argument('--generator-cpu-quota',type=int,default=2)
    parser.add_argument('--replica-cpu-quota',type=int,default=1,help='0 explicitly disables CPU bandwidth quota; default remains 1')
    parser.add_argument('--monotonic-k6-binary',help='opt-in custom Linux executable with completed SDK report.json/SHA')
    run(parser.parse_args())


if __name__=='__main__':main()
