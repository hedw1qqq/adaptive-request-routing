"""Fresh bounded E10 raw observations. No H5 or performance qualification."""
import hashlib
from pathlib import Path
import re

from scripts.artifact_retention import source_file,stream_hash,index_bytes,load_document
from scripts.e10_benchmarks import verify_collection,plan_family
from scripts.validate_contracts import require

MAX_BYTES=32<<20


def overhead_inventory(root,*,max_bytes=MAX_BYTES):
    require(type(max_bytes) is int and 1<=max_bytes<=MAX_BYTES,'invalid overhead byte bound')
    root=Path(root).absolute()
    require(root.is_dir() and not root.is_symlink() and not getattr(root.lstat(),'st_file_attributes',0)&0x400,'unsafe overhead root')
    paths=sorted(root.iterdir(),key=lambda path:path.name);require(5<=len(paths)<=512,'overhead file count bound');entries=[];total=0
    for path in paths:
        with source_file(path) as stream:size,digest=stream_hash(stream,path.name,max_bytes-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=digest))
    return dict(files=entries,total_bytes=total)


def _document(root,name,entries):
    with source_file(root/name) as stream:raw=stream.read((8<<20)+1)
    require(len(raw)<=8<<20 and hashlib.sha256(raw).hexdigest()==entries[name],'overhead metadata changed/exceeds bound')
    return load_document(raw.decode('utf-8'))


def _series(plan,env,collection):
    source=env.get('source',{});require(type(source) is dict,'invalid overhead source metadata')
    files=source.get('files',[]);host=env.get('host',{})
    sha=lambda v:isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) is not None
    known=(type(files) is list and 1<=len(files)<=400 and all(type(f) is dict and isinstance(f.get('path'),str) and
        type(f.get('bytes')) is int and f['bytes']>=0 and sha(f.get('sha256')) for f in files) and
        len({f['path'] for f in files})==len(files) and source.get('tracked_dirty') is False and not source.get('untracked_code') and
        type(host) is dict and all(isinstance(host.get(k),str) and host[k] for k in ('system','release','machine','node')) and
        sha(env.get('go_sha256')) and type(env.get('go_env')) is dict and 'observed_cpus' in env and 'requested_gomaxprocs' in env)
    context=dict(mode=plan['mode'],benchtime=plan['benchtime'],routing_seed=plan['routing_seed'],
        host=host,go_sha256=env.get('go_sha256'),go_env=env.get('go_env'),python=env.get('python'),
        source_files=sorted(files,key=lambda f:f['path']) if known else None,
        cpus=env.get('observed_cpus'),gomaxprocs=env.get('requested_gomaxprocs'),
        cpu_scope=env.get('cpu_metric_scope'),wait_scope=env.get('pick_wait_scope'))
    if plan_family(plan)=='accounting':context['benchmark_family']='accounting'
    if not known:context['unknown_unique_collection']=collection
    return hashlib.sha256(index_bytes(context)).hexdigest(),'observed_context' if known else 'unknown_unique_collection'


def read_overhead(root,*,max_bytes=MAX_BYTES):
    root=Path(root).absolute();before=overhead_inventory(root,max_bytes=max_bytes)
    hashes={e['path']:e['sha256'] for e in before['files']}
    plan=_document(root,'plan.json',hashes);env=_document(root,'environment.json',hashes);report=_document(root,'report.json',hashes)
    require(all(type(d) is dict for d in (plan,env,report)),'invalid overhead metadata document')
    checked=verify_collection(root)
    collection=hashlib.sha256(index_bytes(before)).hexdigest();series,context=_series(plan,env,collection)
    observations=[]
    for row in checked['observations']:
        identity=dict(process_id=collection+':'+row['sample_id'],block_id=collection+':'+str(row['block']))
        if plan_family(plan)=='accounting':identity['pair_id']=f"{collection}:{row['block']}:N{row['n']}:C{row['concurrency']}"
        observations.append(row|identity)
    value=dict(collection_id=collection,series_key=series,group_context=context,mode=checked['mode'],
        status='calculated' if checked['quality_verified'] else 'unavailable',null_reason=None if checked['quality_verified'] else report.get('failure_reason') or 'execution_not_qualified',
        performance_sample=checked['performance_sample'],observations=observations,benchtime=plan['benchtime'],
        planned_repeats=plan['repeats'],routing_seed=plan['routing_seed'],gomaxprocs=plan['gomaxprocs'],cpus=plan['cpus'],
        input_inventory_sha256=collection,input_bytes=before['total_bytes'],plan_sha256=hashes['plan.json'],
        environment_sha256=hashes['environment.json'],source_verified=False,precision_verified=False,
        resource_enforcement_verified=False,qualified_overhead=False,research_results=False,
        missing_sections=['fast_http','lean_reference'])
    if plan_family(plan)=='accounting':value.update(benchmark_family='accounting',missing_sections=['fast_http','microbenchmark'])
    require(overhead_inventory(root,max_bytes=max_bytes)==before,'overhead raw changed during analysis')
    return value
