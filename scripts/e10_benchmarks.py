"""Bounded opt-in E10 microbenchmark collection; no scientific qualification."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
import platform
import random
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone

from scripts.artifact_retention import source_file, stream_hash, index_bytes, sync_directory, publish_directory, load_document
from scripts.build_provenance import bounded_command, git_command, ProvenanceError

ROOT=Path(__file__).resolve().parents[1]
PACKAGE='github.com/hedw1qqq/adaptive-request-routing/routing'
POLICIES=('p2c_lif','p2c_peak_ewma','p2c_dae')
MAX_FILES=512
MAX_BYTES=32<<20
COMMAND_BYTES=64<<10


def require(ok, reason):
    if not ok:raise ValueError(reason)


def integer(value, low, high):return type(value) is int and low<=value<=high


def _same(left,right):
    try:return index_bytes(left)==index_bytes(right)
    except (ValueError,TypeError):return False


def build_plan(*, mode, repeats, benchtime, order_seed, gomaxprocs, cpus, family='policy'):
    require(family in ('policy','accounting'),'invalid E10 family')
    require(mode in ('functional_smoke','pilot','measurement'),'invalid E10 mode')
    require(integer(repeats,1,10) and repeats in ({1} if mode=='functional_smoke' else {1,2,3} if mode=='pilot' else {10}),'invalid E10 repeat count')
    require(isinstance(benchtime,str) and (benchtime=='1x' if mode=='functional_smoke' else re.fullmatch(r'(?:[1-9]|[1-5][0-9]|60)s',benchtime)),
        'invalid E10 benchtime')
    require(integer(order_seed,0,2**63-1) and integer(gomaxprocs,1,256),'invalid E10 seed/GOMAXPROCS')
    require(type(cpus) is list and 1<=len(cpus)<=256 and all(integer(c,0,4095) for c in cpus) and cpus==sorted(set(cpus)),
        'invalid E10 affinity')
    rng=random.Random(order_seed);jobs=[]
    first={(n,c):rng.randrange(2) for n in (4,32,128) for c in (1,64)} if family=='accounting' else {}
    for block in range(1,repeats+1):
        if family=='policy':
            cells=[(p,n,c) for p in POLICIES for n in (4,32,128) for c in (1,64)];rng.shuffle(cells)
            for policy,n,concurrency in cells:
                jobs.append(dict(sample_id=f'e10_{len(jobs)+1:04d}',block=block,policy=policy,n=n,concurrency=concurrency))
        else:
            cells=[(n,c) for n in (4,32,128) for c in (1,64)];rng.shuffle(cells)
            for n,concurrency in cells:
                controls=('full','lean') if (first[n,concurrency]+block-1)%2==0 else ('lean','full')
                for control in controls:
                    jobs.append(dict(sample_id=f'e10acct_{len(jobs)+1:04d}',block=block,policy='p2c_lif',control=control,n=n,concurrency=concurrency))
    return dict(schema_version=1,protocol_version=2,kind='e10_'+('microbenchmark' if family=='policy' else 'accounting')+'_plan',mode=mode,repeats=repeats,
        benchtime=benchtime,order_seed=order_seed,routing_seed=1001,gomaxprocs=gomaxprocs,cpus=cpus,
        measurement_requested=mode!='functional_smoke',research_results=False,jobs=jobs)


def _validate_plan(plan):
    keys=('mode','repeats','benchtime','order_seed','gomaxprocs','cpus')
    require(type(plan) is dict and all(k in plan for k in keys),'invalid E10 plan')
    require(_same(plan,build_plan(**{k:plan[k] for k in keys},family=plan_family(plan))),'E10 plan differs from registered matrix/order')


def plan_family(plan):
    require(type(plan) is dict and plan.get('kind') in ('e10_microbenchmark_plan','e10_accounting_plan'),'invalid E10 plan kind')
    return 'accounting' if plan['kind']=='e10_accounting_plan' else 'policy'


def _kind(plan,suffix):return 'e10_'+('accounting' if plan_family(plan)=='accounting' else 'microbenchmark')+'_'+suffix


def _sample_identity(n,concurrency,gomaxprocs):
    require(type(n) is int and n in (4,32,128) and type(concurrency) is int and concurrency in (1,64) and integer(gomaxprocs,1,256),'invalid sample identity')


def parse_sample(stdout, *, policy,n,concurrency,gomaxprocs,goos,goarch):
    require(policy in POLICIES,'invalid sample identity');_sample_identity(n,concurrency,gomaxprocs)
    return _parse_stdout(stdout,benchmark='BenchmarkE10Cycle/'+policy,
        identity=dict(policy=policy,n=n,concurrency=concurrency,gomaxprocs=gomaxprocs),goos=goos,goarch=goarch)


def parse_accounting_sample(stdout, *, control,n,concurrency,gomaxprocs,goos,goarch):
    require(control in ('full','lean'),'invalid accounting control');_sample_identity(n,concurrency,gomaxprocs)
    return _parse_stdout(stdout,benchmark='BenchmarkE10Accounting/'+control,
        identity=dict(policy='p2c_lif',control=control,n=n,concurrency=concurrency,gomaxprocs=gomaxprocs),goos=goos,goarch=goarch)


def _parse_stdout(stdout,*,benchmark,identity,goos,goarch):
    require(type(stdout) is bytes and len(stdout)<=COMMAND_BYTES,'E10 stdout byte bound/type')
    try:lines=stdout.decode('utf-8',errors='strict').splitlines()
    except UnicodeError as error:raise ValueError('invalid E10 stdout encoding') from error
    headers={};rows=[];passed=0;finished=0
    expected=benchmark+f"/N{identity['n']}/C{identity['concurrency']}"+(f"-{identity['gomaxprocs']}" if identity['gomaxprocs']!=1 else '')
    for line in lines:
        if not line.strip():continue
        if any(line.startswith(key+': ') for key in ('goos','goarch','pkg','cpu')):
            key,value=line.split(': ',1);value=value.strip()
            require(key not in headers and value and not rows,'duplicate/late/empty E10 header');headers[key]=value;continue
        if line.startswith('Benchmark'):
            require(not passed and not finished,'late E10 benchmark row')
            fields=line.split();require(len(fields)>=4 and fields[0]==expected and len(rows)==0,'unexpected E10 result identity/count')
            require(re.fullmatch('[1-9][0-9]*',fields[1]) is not None,'invalid E10 iteration count')
            fields_metrics=fields[2:];require(len(fields_metrics)%2==0,'invalid E10 unit pairs');metrics={}
            for scalar,unit in zip(fields_metrics[::2],fields_metrics[1::2],strict=True):
                require(unit not in metrics,'duplicate E10 metric')
                try:value=float(scalar)
                except ValueError as error:raise ValueError('invalid E10 metric scalar') from error
                require(math.isfinite(value) and value>=0,'nonfinite/negative E10 metric');metrics[unit]=value
            units={'ns/op','B/op','allocs/op','pick-wait-ns/op'}|({'cpu-ns/op'} if goos=='linux' else set())
            require(set(metrics)==units,'missing/unknown/platform-mismatched E10 units')
            rows.append(identity|dict(iterations=int(fields[1]),metrics=metrics));continue
        if line=='PASS':
            require(len(rows)==1 and passed==0 and finished==0,'invalid E10 PASS ordering');passed+=1;continue
        if re.fullmatch(r'ok\s+'+re.escape(PACKAGE)+r'\s+[0-9]+(?:\.[0-9]+)?s',line):
            require(passed==1 and finished==0,'invalid E10 package completion');finished+=1;continue
        raise ValueError('unexpected E10 stdout line')
    require(headers.get('goos')==goos and headers.get('goarch')==goarch and headers.get('pkg')==PACKAGE,
        'missing/mismatched E10 platform/package header')
    require(len(rows)==1 and passed==finished==1,'incomplete E10 result')
    return rows[0]


def _parse_job(plan,job,stdout,goenv):
    common=dict(n=job['n'],concurrency=job['concurrency'],gomaxprocs=plan['gomaxprocs'],goos=goenv['GOOS'],goarch=goenv['GOARCH'])
    if plan_family(plan)=='accounting':return parse_accounting_sample(stdout,control=job['control'],**common)
    return parse_sample(stdout,policy=job['policy'],**common)


def _sha(path):
    with source_file(path) as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def source_snapshot(repo):
    names=git_command(repo,'ls-files','-z','--','*.go','go.mod','go.sum','toolchain.lock.json').decode('utf-8').split('\0')
    names=[name for name in names if name]
    # Capture the Python runner/helper even before their first commit in smoke mode.
    names=sorted(set(names)|{'scripts/e10_benchmarks.py','scripts/build_provenance.py','scripts/artifact_retention.py'})
    require(1<=len(names)<=400,'E10 source file bound')
    entries=[];total=0
    for name in names:
        path=repo/name
        require(path.resolve().is_relative_to(repo.resolve()) and not name.startswith('docs/presentations/'),'invalid E10 source path')
        with source_file(path) as stream:size,digest=stream_hash(stream,name,(8<<20)-total)
        total+=size;entries.append(dict(path=name,bytes=size,sha256=digest))
    head=git_command(repo,'rev-parse','HEAD').decode('ascii').strip()
    require(re.fullmatch('[0-9a-f]{40}',head) is not None,'invalid E10 Git commit')
    dirty=bool(git_command(repo,'status','--porcelain','--untracked-files=no').strip())
    untracked=git_command(repo,'ls-files','--others','--exclude-standard','-z','--','routing','internal','cmd','scripts','analysis','schemas').decode('utf-8').split('\0')
    return dict(commit=head,tracked_dirty=dirty,untracked_code=[p for p in untracked if p],files=entries,source_verified=False)


def _write(path,value):
    with path.open('xb') as stream:
        stream.write(index_bytes(value));stream.flush();os.fsync(stream.fileno())


def _seal(stage):
    paths=sorted(stage.iterdir());require(len(paths)+2<=MAX_FILES,'E10 artifact file bound')
    entries=[];total=0
    for path in paths:
        require(path.is_file() and not path.is_symlink(),'non-flat E10 artifact')
        with source_file(path) as stream:size,digest=stream_hash(stream,path.name,MAX_BYTES-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=digest))
    with source_file(stage/'plan.json') as stream:plan=load_document(stream.read(8<<20).decode('utf-8'))
    _write(stage/'manifest.json',dict(kind=_kind(plan,'inventory'),schema_version=1,protocol_version=2,
        files=entries,total_bytes=total,research_results=False))
    checks=''.join(_sha(path)+'  '+path.name+'\n' for path in sorted(stage.iterdir()))
    with (stage/'SHA256SUMS').open('xb') as stream:stream.write(checks.encode('ascii'));stream.flush();os.fsync(stream.fileno())
    require(sum(p.stat().st_size for p in stage.iterdir())<=MAX_BYTES,'E10 artifact total byte bound');sync_directory(stage)


def verify_collection(root):
    """Read-only storage and sample semantics; never attests source/accuracy."""
    root=Path(root).absolute()
    require(root.is_dir() and not root.is_symlink() and not getattr(root.lstat(),'st_file_attributes',0)&0x400,'unsafe E10 artifact root')
    paths=sorted(root.iterdir());require(1<=len(paths)<=MAX_FILES,'E10 artifact file bound')
    documents={};entries=[];total=0
    for path in paths:
        require(path.is_file() and not path.is_symlink(),'non-flat E10 artifact')
        with source_file(path) as stream:size,digest=stream_hash(stream,path.name,MAX_BYTES-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=digest))
        if path.name.endswith('.json') or path.name=='SHA256SUMS':
            require(size<=8<<20,'E10 metadata bound')
            with source_file(path) as stream:documents[path.name]=stream.read()
    needed={'plan.json','environment.json','report.json','manifest.json','SHA256SUMS'}
    require(needed<=documents.keys(),'incomplete E10 artifact')
    plan=load_document(documents['plan.json'].decode('utf-8'))
    _validate_plan(plan)
    manifest=load_document(documents['manifest.json'].decode('utf-8'))
    payload=[e for e in entries if e['path'] not in ('manifest.json','SHA256SUMS')]
    require(_same(manifest,dict(kind=_kind(plan,'inventory'),schema_version=1,protocol_version=2,
        files=payload,total_bytes=sum(e['bytes'] for e in payload),research_results=False)),'E10 manifest mismatch')
    checks=''.join(e['sha256']+'  '+e['path']+'\n' for e in entries if e['path']!='SHA256SUMS').encode('ascii')
    require(documents['SHA256SUMS']==checks,'E10 checksums mismatch')
    report=load_document(documents['report.json'].decode('utf-8'))
    meta=load_document(documents['environment.json'].decode('utf-8'))
    require(isinstance(report,dict) and report.get('kind')==_kind(plan,'execution') and
        type(report.get('schema_version')) is int and report['schema_version']==1 and type(report.get('protocol_version')) is int and report['protocol_version']==2,'invalid E10 plan/report')
    require(all(report.get(k) is False for k in ('research_results','source_verified','qualified_overhead')),'invalid E10 scientific flags')
    samples=report.get('samples');require(type(samples) is list and len(samples)<=len(plan['jobs']),'invalid E10 attempt count')
    allowed=needed|{name+'.'+suffix for name in ('go-env','go-version','publication-probe') for suffix in ('stdout','stderr')}
    for sample,job in zip(samples,plan['jobs']):
        require(type(sample) is dict and _same({k:sample.get(k) for k in job},job),'E10 sample/order mismatch')
        allowed|={job['sample_id']+'.stdout',job['sample_id']+'.stderr'}
    require({p.name for p in paths}<=allowed,'unexpected E10 payload')
    require(all(e['bytes']<=COMMAND_BYTES for e in entries if e['path'].endswith(('.stdout','.stderr'))),'E10 raw stream bound')
    completed=sum(s.get('status')=='completed' for s in samples)
    require(type(report.get('completed_samples')) is int and report['completed_samples']==completed,'E10 completion count mismatch')
    good=report.get('status')=='completed' and len(samples)==completed==len(plan['jobs']) and report.get('affinity_restored') is True
    require(report.get('status') in ('completed','failed','aborted') and report.get('quality_verified') is good,'invalid E10 execution status')
    require(report.get('performance_sample') is (good and plan['measurement_requested']),'invalid E10 performance claim')
    if good:
        require({'go-env.stdout','go-env.stderr','go-version.stdout','go-version.stderr'}<={p.name for p in paths},'missing E10 environment streams')
        with source_file(root/'go-env.stdout') as stream:raw_env=load_document(stream.read(COMMAND_BYTES+1).decode('utf-8'))
        with source_file(root/'go-version.stdout') as stream:raw_version=stream.read(COMMAND_BYTES+1).decode('utf-8').strip()
        require(raw_env==meta['go_env'] and raw_version==meta['go_version']==f"go version {raw_env['GOVERSION']} {raw_env['GOOS']}/{raw_env['GOARCH']}",'E10 raw/saved Go environment mismatch')
        if meta.get('publication',{}).get('mode')=='windows_native_helper':
            require({'publication-probe.stdout','publication-probe.stderr'}<={p.name for p in paths},'missing native publication probe')
            with source_file(root/'publication-probe.stdout') as stream:probe=load_document(stream.read(COMMAND_BYTES+1).decode('utf-8'))
            require(probe.get('status')=='native_no_replace_supported' and probe.get('python')==meta['python'],'invalid native publication probe')
    observations=[]
    for job in plan['jobs']:
        sample=next((s for s in samples if s['sample_id']==job['sample_id']),None)
        row=job|dict(available=False,reason='not_started' if sample is None else 'execution_not_qualified',metrics=None)
        if sample is not None and sample.get('status')=='completed':
            require(type(sample.get('exit_code')) is int and sample['exit_code']==0,'invalid successful E10 exit code')
            require(_same(meta.get('observed_cpus'),plan['cpus']) and type(meta.get('requested_gomaxprocs')) is int and meta['requested_gomaxprocs']==plan['gomaxprocs'],'E10 resource metadata mismatch')
            goenv=meta['go_env'];pin=meta['toolchain_pins']
            require(goenv['GOVERSION']=='go'+pin['go'] and goenv['GOOS']=='linux' and goenv['GOOS']+'/'+goenv['GOARCH']==pin['target'],'invalid E10 pinned Go identity')
            prefix=root/job['sample_id']
            for suffix in ('.stdout','.stderr'):require(Path(str(prefix)+suffix).is_file(),'missing E10 raw stream')
            with source_file(Path(str(prefix)+'.stdout')) as stream:raw=stream.read(COMMAND_BYTES+1)
            parsed=_parse_job(plan,job,raw,goenv)
            require(_same(sample.get('result'),parsed),'E10 saved result differs from raw')
            if good:row.update(available=True,reason=None,metrics=parsed['metrics'],iterations=parsed['iterations'])
        elif sample is not None:require(sample.get('status')=='failed','invalid E10 attempt lifecycle')
        observations.append(row)
    # Late guards also protect a caller that reuses the returned observations.
    require([p.name for p in sorted(root.iterdir())]==[p.name for p in paths] and all(_sha(root/e['path'])==e['sha256'] for e in entries),'E10 artifact changed during verification')
    return dict(kind=_kind(plan,'verification'),status='storage_and_sample_semantics_verified',research_results=False,
        mode=plan['mode'],quality_verified=good,performance_sample=report['performance_sample'],observations=observations,
        source_verified=False,accuracy_verified=False,qualified_overhead=False,total_bytes=total)


def _probe_publication(base):
    stage=Path(tempfile.mkdtemp(prefix='.e10-probe-',dir=base));target=stage.with_name(stage.name+'-published')
    try:publish_directory(stage,target);sync_directory(base)
    finally:
        for path in (stage,target):
            require(path.parent==base and path.name.startswith('.e10-probe-'),'invalid owned publication probe')
            if path.exists():path.rmdir()  # Only our empty probe, never raw trees.


def _publication_base():
    base=(ROOT/'experiment-data/overhead').absolute()
    for parent in (ROOT,ROOT/'experiment-data',base):
        require(parent.is_dir() and not parent.is_symlink() and not getattr(parent.lstat(),'st_file_attributes',0)&0x400,'unsafe native publication ancestor')
    return base


def publication_probe(base):
    require(os.name=='nt','publication helper requires native Windows Python')
    requested=Path(base).absolute();base=_publication_base()
    require(requested==base and requested.resolve()==base.resolve(),'foreign publication base')
    require(base.is_dir() and not base.is_symlink(),'invalid publication base')
    _probe_publication(base)
    return dict(status='native_no_replace_supported',base=str(base),python=platform.python_version(),research_results=False)


def publish_staged(stage,destination):
    require(os.name=='nt','publication helper requires native Windows Python')
    stage=Path(stage).absolute();destination=Path(destination).absolute();base=_publication_base()
    require(stage.parent==destination.parent==base and stage.resolve().parent==destination.resolve().parent==base.resolve(),'foreign publication paths')
    require(stage.name.startswith('.e10-stage-') and re.fullmatch(r'e10_[A-Za-z0-9_-]{1,64}',destination.name) is not None,'invalid publication identity')
    require(not destination.exists() and not destination.is_symlink(),'publication target exists')
    before=verify_collection(stage);manifest_sha=_sha(stage/'manifest.json')
    publish_directory(stage,destination);sync_directory(base)
    require(verify_collection(destination)==before and _sha(destination/'manifest.json')==manifest_sha,'E10 publication changed payload')
    return dict(status='published_native_no_replace',manifest_sha256=manifest_sha,research_results=False)


def _windows_publisher(python,repo,base,invoke):
    executable=Path(python).resolve(strict=True);digest=_sha(executable)
    def translated(path):
        raw,_=invoke(['wslpath','-w',str(path)],cwd=repo,timeout=30,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES)
        lines=raw.decode('utf-8').splitlines();require(len(lines)==1 and PureWindowsPath(lines[0]).is_absolute(),'invalid Windows path translation')
        return lines[0]
    windows_base=translated(base)
    prefix=[str(executable),'-B','-X','utf8','-m','scripts.e10_benchmarks']
    stdout,stderr=invoke(prefix+['--publication-probe',windows_base],cwd=repo,timeout=30,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES)
    probe=load_document(stdout.decode('utf-8'));pin=load_document((repo/'toolchain.lock.json').read_text('utf-8'))
    require(probe.get('status')=='native_no_replace_supported' and probe.get('python')==pin['python_development'] and
        PureWindowsPath(probe['base'])==PureWindowsPath(windows_base),'native publication probe mismatch')
    def publish(stage,destination):
        require(_sha(executable)==digest,'native publication Python changed')
        result,_=invoke(prefix+['--publish-stage',translated(stage),'--output',translated(destination)],cwd=repo,
            timeout=60,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES,
            evidence_prefix=base/('.'+destination.name+'-publication'))
        require(load_document(result.decode('utf-8')).get('status')=='published_native_no_replace','native publication failed')
        require(verify_collection(destination)['status']=='storage_and_sample_semantics_verified','native published artifact invalid')
    return publish,dict(mode='windows_native_helper',executable=str(executable),sha256=digest),stdout,stderr


def collect(plan, destination, *, repo=ROOT,go='go',operator_ready=False,invoke=bounded_command,publication_python=None):
    _validate_plan(plan)
    require(type(operator_ready) is bool and (plan['mode']=='functional_smoke' or operator_ready),'fresh readiness required for measured E10 group')
    destination=Path(destination).absolute();repo=Path(repo).absolute()
    require(not destination.exists() and not destination.is_symlink(),'E10 destination must be fresh')
    base=repo/'experiment-data'/'overhead'
    require(destination.parent==base and re.fullmatch(r'e10_[A-Za-z0-9_-]{1,64}',destination.name) is not None,
        'E10 output must be a fresh session under experiment-data/overhead')
    for parent in (repo,repo/'experiment-data'):
        require(parent.is_dir() and not parent.is_symlink() and not getattr(parent.lstat(),'st_file_attributes',0)&0x400,'unsafe E10 output ancestor')
    if not base.exists():base.mkdir()
    require(base.is_dir() and not base.is_symlink() and not getattr(base.lstat(),'st_file_attributes',0)&0x400,'unsafe E10 output parent')
    require(sys.platform.startswith('linux') and hasattr(os,'sched_getaffinity'),'E10 collector requires Linux affinity/CPU counters')
    if publication_python is None:
        try:_probe_publication(base)
        except (OSError,ValueError) as error:raise ValueError('atomic publication unavailable; WSL on Windows requires explicit --publication-python') from error
        publisher=publish_directory;publication=dict(mode='native_atomic_no_replace');probe_streams=None
    else:
        require(all(not (base/('.'+destination.name+'-publication'+suffix)).exists() for suffix in ('.stdout','.stderr')),'native publication logs already exist')
        publisher,publication,probe_stdout,probe_stderr=_windows_publisher(publication_python,repo,base,invoke)
        probe_streams=(probe_stdout,probe_stderr)
    executable=shutil.which(go);require(executable is not None,'Go executable unavailable')
    executable=str(Path(executable).resolve(strict=True));executable_sha=_sha(Path(executable))
    original=set(os.sched_getaffinity(0));require(set(plan['cpus'])<=original,'requested E10 affinity unavailable')
    sources=source_snapshot(repo)
    require(plan['mode']=='functional_smoke' or not sources['tracked_dirty'] and not sources['untracked_code'],'measured E10 requires clean committed source')
    environment=os.environ.copy();environment.update(GOMAXPROCS=str(plan['gomaxprocs']),GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off')
    stage=Path(tempfile.mkdtemp(prefix='.e10-stage-',dir=destination.parent))
    _write(stage/'plan.json',plan)
    if probe_streams is not None:
        for suffix,raw in zip(('.stdout','.stderr'),probe_streams,strict=True):
            with (stage/('publication-probe'+suffix)).open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    report=dict(kind=_kind(plan,'execution'),schema_version=1,protocol_version=2,status='running',samples=[],
        performance_sample=plan['measurement_requested'],research_results=False,source_verified=False,
        qualified_overhead=False,failure_reason=None)
    failure=None;meta=dict(source=sources,go_executable=executable,go_sha256=executable_sha,
        host=dict(system=platform.system(),release=platform.release(),machine=platform.machine(),node=platform.node()),
        python=platform.python_version(),publication=publication,requested_cpus=plan['cpus'],requested_gomaxprocs=plan['gomaxprocs'],
        affinity_evidence_scope='collector readback before/after; inherited by child, not sampled child runtime enforcement',
        cpu_metric_scope='Linux process user+system including runtime/GC/harness; not exclusive policy CPU',
        pick_wait_scope='Pick wait only; excludes Complete wait',accuracy_verified=False)
    try:
        os.sched_setaffinity(0,plan['cpus']);meta['observed_cpus']=sorted(os.sched_getaffinity(0));require(meta['observed_cpus']==plan['cpus'],'affinity readback mismatch')
        raw,_=invoke([executable,'env','-json','GOVERSION','GOOS','GOARCH','CGO_ENABLED'],cwd=repo,env=environment,
            timeout=30,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES,evidence_prefix=stage/'go-env')
        goenv=load_document(raw.decode('utf-8'));require(type(goenv) is dict and set(goenv)=={'GOVERSION','GOOS','GOARCH','CGO_ENABLED'},'invalid Go env')
        with source_file(repo/'toolchain.lock.json') as stream:pin=load_document(stream.read(1<<20).decode('utf-8'))
        require(goenv['GOVERSION']=='go'+pin['go'] and goenv['GOOS']=='linux' and goenv['GOOS']+'/'+goenv['GOARCH']==pin['target'],'unexpected pinned Go toolchain/platform')
        meta['go_env']=goenv;meta['toolchain_pins']=dict(go=pin['go'],target=pin['target'])
        version,_=invoke([executable,'version'],cwd=repo,env=environment,timeout=30,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES,evidence_prefix=stage/'go-version')
        require(version.decode('utf-8').strip()==f"go version {goenv['GOVERSION']} {goenv['GOOS']}/{goenv['GOARCH']}",'Go version/env mismatch')
        meta['go_version']=version.decode('utf-8').strip();_write(stage/'environment.json',meta)
        for job in plan['jobs']:
            require(source_snapshot(repo)==sources,'E10 source changed')
            benchmark,variant=('BenchmarkE10Accounting',job['control']) if plan_family(plan)=='accounting' else ('BenchmarkE10Cycle',job['policy'])
            selection=f"^{benchmark}$/^{variant}$/^N{job['n']}$/^C{job['concurrency']}$"
            argv=[executable,'test','./routing','-run=^$','-bench='+selection,'-benchtime='+plan['benchtime'],'-count=1','-cpu='+str(plan['gomaxprocs']),'-benchmem']
            sample=job|dict(argv=argv,status='running',exit_code=None,started_utc=datetime.now(timezone.utc).isoformat())
            report['samples'].append(sample)
            try:
                stdout,_=invoke(argv,cwd=repo,env=environment,timeout=300,max_stdout=COMMAND_BYTES,max_stderr=COMMAND_BYTES,evidence_prefix=stage/job['sample_id'])
                sample['exit_code']=0
                sample['result']=_parse_job(plan,job,stdout,goenv)
                sample['status']='completed'
            except BaseException as error:
                sample.update(status='failed',exit_code=getattr(error,'returncode',sample['exit_code']),reason=type(error).__name__+': '+str(error));raise
            finally:sample['ended_utc']=datetime.now(timezone.utc).isoformat()
        require(source_snapshot(repo)==sources and _sha(Path(executable))==meta['go_sha256'],'E10 source/toolchain changed')
        require(sorted(os.sched_getaffinity(0))==plan['cpus'],'E10 final affinity mismatch')
        report['status']='completed'
    except BaseException as error:
        failure=error;report.update(status='aborted' if isinstance(error,KeyboardInterrupt) else 'failed',failure_reason=type(error).__name__+': '+str(error))
    finally:
        try:
            os.sched_setaffinity(0,original);require(set(os.sched_getaffinity(0))==original,'E10 affinity restoration mismatch')
            report['affinity_restored']=True
        except BaseException as error:
            report.update(status='failed',affinity_restored=False,affinity_restore_error=type(error).__name__+': '+str(error))
            failure=error if failure is None else BaseExceptionGroup('E10 execution and affinity restoration failed',[failure,error])
    report['completed_samples']=sum(s['status']=='completed' for s in report['samples'])
    report['quality_verified']=report['status']=='completed' and report['completed_samples']==len(plan['jobs'])
    report['performance_sample']=plan['measurement_requested'] and report['quality_verified']
    if not (stage/'environment.json').exists():_write(stage/'environment.json',meta)
    _write(stage/'report.json',report)
    try:_seal(stage)
    except BaseException as error:
        report.update(status='failed_retention',quality_verified=False,performance_sample=False,retention_error=type(error).__name__+': '+str(error))
        temporary=stage/'failed-report.json';_write(temporary,report);os.replace(temporary,stage/'report.json')
        if failure is not None:raise BaseExceptionGroup('E10 execution and retention failed; preserved '+str(stage),[failure,error])
        raise ValueError('E10 retention failed; preserved '+str(stage)) from error
    publisher(stage,destination);sync_directory(destination.parent)
    if failure is not None:raise ValueError('E10 attempt retained at '+str(destination)) from failure
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--family',choices=('policy','accounting'),default='policy')
    parser.add_argument('--mode',choices=('functional_smoke','pilot','measurement'),default='functional_smoke')
    parser.add_argument('--repeats',type=int,default=None)
    parser.add_argument('--benchtime',default=None);parser.add_argument('--order-seed',type=int,default=91001)
    parser.add_argument('--gomaxprocs',type=int,default=4);parser.add_argument('--cpus',default='0,1,2,3')
    parser.add_argument('--output',type=Path);parser.add_argument('--go',default='go')
    parser.add_argument('--execute',action='store_true');parser.add_argument('--operator-ready',action='store_true')
    parser.add_argument('--publication-python',type=Path,help='explicit Windows Python executable for WSL /mnt/c publication')
    parser.add_argument('--publication-probe',type=Path,help='native Windows publication capability check; does not run Go')
    parser.add_argument('--publish-stage',type=Path,help='native Windows publication of an already sealed E10 stage; does not run Go')
    args=parser.parse_args()
    require(not (args.publication_probe and args.publish_stage),'choose one publication helper operation')
    if args.publication_probe or args.publish_stage:
        require(not args.execute and args.publication_python is None,'publication helper does not collect samples')
        if args.publication_probe:print(json.dumps(publication_probe(args.publication_probe)))
        else:
            require(args.output is not None,'--publish-stage requires --output');print(json.dumps(publish_staged(args.publish_stage,args.output)))
        return
    try:cpus=[int(v) for v in args.cpus.split(',')]
    except ValueError:parser.error('invalid CPU list')
    plan=build_plan(mode=args.mode,repeats=args.repeats if args.repeats is not None else 10 if args.mode=='measurement' else 1,
        benchtime=args.benchtime or ('1x' if args.mode=='functional_smoke' else '1s'),order_seed=args.order_seed,gomaxprocs=args.gomaxprocs,cpus=cpus,family=args.family)
    if not args.execute:print(json.dumps(plan));return
    require(args.output is not None,'--execute requires --output')
    print(json.dumps(collect(plan,args.output,go=args.go,operator_ready=args.operator_ready,publication_python=args.publication_python)))


if __name__=='__main__':main()
