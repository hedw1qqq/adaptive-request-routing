"""Bounded direct k6 -> one replica observation; never a frozen C_ref or H2 proof."""
import argparse
import hashlib
import json
import re
import subprocess
import uuid
from pathlib import Path

from analysis.cohorts import summarize_cohort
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


def validate_inputs(replica,rate,seconds,warmup,vus,seed,replica_cpus,generator_cpus,ncpu):
    cf.require(replica in ('replica-1','replica-2','replica-3','replica-4'),'invalid replica')
    cf.require(type(rate) is int and 1<=rate<=4000,'invalid rate')
    cf.require(type(seconds) is int and 10<=seconds<=120,'invalid measurement duration')
    cf.require(type(warmup) is int and 0<=warmup<=90,'invalid warmup duration')
    cf.require((seconds+warmup)*rate<=100000,'direct probe exceeds event budget')
    cf.require(type(vus) is int and 1<=vus<=2048,'invalid VU bound')
    cf.require(type(seed) is int and 0<=seed<2**64,'invalid seed')
    a,b=cpu_set(replica_cpus),cpu_set(generator_cpus)
    cf.require(type(ncpu) is int and ncpu>0 and max(a|b)<ncpu,'guest CPU unavailable')
    cf.require(not a&b,'replica/generator guest CPU sets overlap')


def direct_summary(clients,records,summary,*,run_id,replica,warmup,seconds):
    validate_document('generator-summary',summary)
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
    quality=physical['physical_complete'] and summary['dropped_iterations']==0 and 0<=summary['planned']-summary['actual']<=1
    return dict(physical_audit=physical,measurement=cohort,quality_verified=quality,
        quality_reason=None if quality else 'physical_incomplete_generator_drops_or_pacing_gap',
        observed_physical_terminals=len(terminals),clients_without_physical=len(ids-set(terminals)),
        native_error_bound_ns=None,provisional_C_ref_rps=None,precision_verified=False,research_results=False)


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


def projection(container):
    return dict(container_id=container['Id'],image_id=container['Image'],state=container['State'],
        labels=container['Config']['Labels'],command=container['Config']['Cmd'],entrypoint=container['Config']['Entrypoint'],
        host_config={key:container['HostConfig'][key] for key in ('NanoCpus','CpusetCpus','Memory','ReadonlyRootfs')})


def write_manifest(directory):
    entries=[];total=0
    for path in sorted(directory.iterdir()):
        cf.require(path.is_file() and len(entries)<64,'unexpected calibration output')
        with source_file(path) as stream:size,sha=stream_hash(stream,path.name,(256<<20)-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=sha))
    cf.write_json(directory/'manifest.json',dict(kind='direct_calibration_file_manifest',schema_version=1,
        research_results=False,independent_backup=False,files=entries,total_bytes=total))
    rows=[f"{e['sha256']}  {e['path']}\n" for e in entries]
    rows.append(hashlib.sha256((directory/'manifest.json').read_bytes()).hexdigest()+'  manifest.json\n')
    with (directory/'SHA256SUMS').open('x',encoding='utf-8',newline='\n') as stream:stream.write(''.join(rows))


def run(args):
    info=json.loads(cf.command(['docker','info','--format','{{json .}}']).stdout)
    validate_inputs(args.replica,args.rate,args.seconds,args.warmup,args.vus,args.seed,args.replica_cpus,args.generator_cpus,info['NCPU'])
    env,lock=cf.image_environment()
    nonce=uuid.uuid4().hex[:12];project='arr-functional-'+nonce;run_id='calibration_direct_'+nonce
    parent=cf.ROOT/'experiment-data'/'calibration';parent.mkdir(parents=True,exist_ok=True)
    directory=parent/run_id;directory.mkdir(mode=0o755)
    env.update(ARR_ARTIFACT_DIR=str(directory),ARR_BUILD_ID='fixture',ARR_RUN_ID=run_id,ARR_POLICY='round_robin',ARR_VARIANT='default')
    replica=args.replica
    report=dict(kind='direct_replica_calibration_observation',schema_version=1,protocol_version=2,
        purpose='limited_calibration_probe',run_id=run_id,status='failed',failure_reason='not_completed',cleanup_verified=False,
        research_results=False,source_verified=False,resource_isolation_verified=False,precision_verified=False,independent_backup=False)
    cf.write_json(directory/'inputs.json',vars(args))
    cf.write_json(directory/'environment.json',{key:info.get(key) for key in ('ID','ServerVersion','OSType','Architecture','KernelVersion','NCPU','MemTotal','CgroupDriver','CgroupVersion')})
    cf.write_json(directory/'owner.json',dict(project=project,run_id=run_id,kind=report['kind'],research_results=False,environment=cf.captured_environment(env),images=lock,
        observed_commit=cf.command(['git','rev-parse','HEAD']).stdout.decode().strip(),observed_git_status=cf.command(['git','status','--porcelain']).stdout.decode()))
    plan=json.loads((cf.ROOT/'load/functional-plan.json').read_text(encoding='utf-8'))
    plan.update(run_id=run_id,endpoint=f'http://{replica}:8080/v1/work',workload_seed=str(args.seed),start_rate_rps=args.rate,
        stages=[dict(duration_ms=(args.warmup+args.seconds)*1000,target_rate_rps=args.rate)],preallocated_vus=args.vus,max_vus=args.vus,
        client_deadline_ms=2500,graceful_stop_ms=5000)
    validate_document('load-plan',plan);cf.write_json(directory/'load-plan.json',plan)
    override={'services':{replica:dict(cpuset=args.replica_cpus,cpus=1,mem_limit='512m',environment={'GOMAXPROCS':'1'},
        command=['--listen=0.0.0.0:8080','--admin-listen=0.0.0.0:9081',f'--id={replica}',f'--run-id={run_id}',
            '--workers=4','--queue=64','--profile=delay','--distribution=deterministic','--mean=10ms','--short=10ms','--long=10ms',
            '--long-fraction=0','--response-bytes=256',f'--workload-seed={args.seed}','--fault-seed=201001']),
        'generator':dict(cpuset=args.generator_cpus,cpus=2,mem_limit='2g')}}
    cf.write_json(directory/'override.json',override)
    base=cf.compose_args(project)+['-f',str(directory/'override.json')]
    error=None;owned=False;clients=summary=None
    try:
        cf.require(not cf.inspect_project(project),'project already exists')
        owned=True
        capture(base+['config','--format','json'],env,directory,'compose-resolved',30)
        capture(base+['up','-d','--no-build',replica],env,directory,'start',90)
        binding=cf.command(base+['port',replica,'9081'],env).stdout.decode().strip()
        cf.require(re.fullmatch(r'127\.0\.0\.1:\d+',binding),'unsafe admin binding')
        admin='http://'+binding;cf.wait_http(admin+'/readyz',30)
        cf.write_json(directory/'runtime-before.json',cf.get_json(admin+'/admin/v1/runtime'))
        cf.write_json(directory/'settings-before.json',[projection(c) for c in cf.inspect_project(project)])
        raw=capture(base+['run','--no-deps','--name',project+'-generator','generator'],env,directory,'k6',args.warmup+args.seconds+45)
        clients,summary=cf.parse_generator_output(raw)
        with (directory/'client-events.jsonl').open('x',encoding='utf-8') as stream:
            for row in clients:stream.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
        cf.write_json(directory/'generator-summary.json',summary)
        cf.write_json(directory/'runtime-after.json',cf.get_json(admin+'/admin/v1/runtime'))
        cf.write_json(directory/'settings-after.json',[projection(c) for c in cf.inspect_project(project)])
    except BaseException as caught:error=caught
    finally:
        try:
            containers=[c for c in cf.inspect_project(project) if c['Config']['Labels'].get('com.docker.compose.service')==replica] if owned else []
            if owned and error is None:cf.require(len(containers)==1,'missing replica at collection')
            if containers:
                capture(base+['stop','--timeout','10',replica],env,directory,'stop',30)
                containers=[c for c in cf.inspect_project(project) if c['Config']['Labels'].get('com.docker.compose.service')==replica]
                cf.require(len(containers)==1 and containers[0]['State']['ExitCode']==0,'replica did not drain')
                raw=capture(['docker','logs',containers[0]['Id']],env,directory,'replica',30)
                records=[json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
                if clients is not None and error is None:
                    report.update(direct_summary(clients,records,summary,run_id=run_id,replica=replica,warmup=args.warmup,seconds=args.seconds))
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
        if error is not None:report.update(status='failed',failure_reason=type(error).__name__+': '+str(error))
        cf.write_json(directory/'report.json',report);write_manifest(directory)
    print(json.dumps(dict(output=str(directory),status=report['status'],quality_verified=report.get('quality_verified'),research_results=False)))
    if error is not None:raise error
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replica',default='replica-1');parser.add_argument('--rate',type=int,required=True)
    parser.add_argument('--seconds',type=int,default=20);parser.add_argument('--warmup',type=int,default=10)
    parser.add_argument('--vus',type=int,default=32);parser.add_argument('--seed',type=int,default=1001)
    parser.add_argument('--replica-cpus',default='0');parser.add_argument('--generator-cpus',default='8-11')
    run(parser.parse_args())


if __name__=='__main__':main()
