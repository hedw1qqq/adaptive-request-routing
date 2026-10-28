"""Offline auxiliary calibration replay. No Docker, metrology or capacity approval."""
import hashlib
from itertools import zip_longest
from pathlib import Path
import stat

from scripts.artifact_retention import source_file,stream_hash,index_bytes,safe_path
from scripts.verify_run import RunReader,parse_document,expected_work_class
from scripts.validate_contracts import require,validate_document
from scripts import calibration_direct as direct,calibration_equal as equal
from scripts.monotonic_direct import CLOCK_SOURCE,parse_stream

MAX_BYTES=1<<30
MAX_RECORDS=1000000


def calibration_inventory(root,*,max_bytes=MAX_BYTES):
    require(type(max_bytes) is int and 1<=max_bytes<=MAX_BYTES,'invalid calibration byte bound')
    root=Path(root).absolute();info=root.lstat()
    require(stat.S_ISDIR(info.st_mode) and not root.is_symlink() and not getattr(info,'st_file_attributes',0)&0x400,
        'unsafe calibration root')
    paths=sorted(root.iterdir());require(3<=len(paths)<=66,'calibration file count bound')
    entries=[];total=0
    for path in paths:
        safe_path(path.name)
        with source_file(path) as source:size,digest=stream_hash(source,path.name,max_bytes-total)
        total+=size;entries.append(dict(path=path.name,bytes=size,sha256=digest))
    hashes={e['path']:e['sha256'] for e in entries}
    reader=RunReader(root,hashes,MAX_RECORDS)
    manifest=reader.document('manifest.json')
    require(manifest['kind']=='direct_calibration_file_manifest' and type(manifest['schema_version']) is int and
        manifest['schema_version']==1 and manifest['research_results'] is False,'invalid calibration manifest')
    payloads=[e for e in entries if e['path'] not in ('manifest.json','SHA256SUMS')]
    require(isinstance(manifest['files'],list) and all(isinstance(e,dict) and type(e.get('bytes')) is int
        for e in manifest['files']) and type(manifest['total_bytes']) is int,'invalid calibration inventory numeric types')
    require(manifest['files']==payloads and manifest['total_bytes']==sum(e['bytes'] for e in payloads),
        'calibration manifest/member mismatch')
    budget=manifest.get('max_payload_bytes',256<<20)
    require(type(budget) is int and 1<=budget<=512<<20 and manifest['total_bytes']<=budget,
        'calibration manifest payload budget mismatch')
    expected=''.join(e['sha256']+'  '+e['path']+'\n' for e in payloads)+hashes['manifest.json']+'  manifest.json\n'
    require(reader.bytes('SHA256SUMS')==expected.encode('ascii'),'calibration checksum mismatch')
    return dict(files=entries,total_bytes=total)


def _blob(reader,name,bound):
    require(name in reader.hashes,'missing calibration stream')
    with source_file(reader.root/name) as source:raw=source.read(bound+1)
    require(len(raw)<=bound and hashlib.sha256(raw).hexdigest()==reader.hashes[name],'calibration stream bound/hash')
    reader.events+=raw.count(b'\n');require(reader.events<=reader.max_events,'aggregate record budget exceeded')
    return raw


def _identity(reader,inputs,run_id,clock,path_kind):
    requested={k:v for k,v in inputs.items() if k not in ('rate','seed','monotonic_k6_binary')}
    environment=reader.document('environment.json') if 'environment.json' in reader.hashes else dict(unknown=run_id)
    settings=reader.document('settings-before.json') if 'settings-before.json' in reader.hashes else []
    require(isinstance(environment,dict) and isinstance(settings,list),'invalid captured calibration environment/settings')
    reference=reader.document('producer-reference.json') if 'producer-reference.json' in reader.hashes else {}
    require(isinstance(reference,dict) and all(isinstance(s,dict) for s in settings),'invalid calibration source metadata')
    if not isinstance(environment.get('ID'),str) or not environment['ID'].strip():
        environment=dict(captured=environment,unknown_machine=run_id)
    observed=[dict(role=s.get('labels',{}).get('com.docker.compose.service','unknown:'+run_id),
        **{k:s.get(k) for k in ('image_id','host_config','gomaxprocs')}) for s in settings]
    observed.sort(key=lambda s:index_bytes(s))
    value=dict(path_kind=path_kind,requested=requested,environment=environment,
        observed_settings=observed or dict(unknown=run_id),clock_source=clock,
        sdk_sha256=reference.get('sha256') or 'unknown:'+run_id)
    return hashlib.sha256(index_bytes(value)).hexdigest(),reference


def read_calibration(root,*,max_bytes=MAX_BYTES,max_records=MAX_RECORDS):
    require(type(max_records) is int and 1<=max_records<=MAX_RECORDS,'invalid calibration record bound')
    root=Path(root).absolute();before=calibration_inventory(root,max_bytes=max_bytes)
    reader=RunReader(root,{e['path']:e['sha256'] for e in before['files']},max_records)
    inputs=reader.document('inputs.json');report=reader.document('report.json');owner=reader.document('owner.json')
    require(all(isinstance(v,dict) for v in (inputs,report,owner)),'calibration objects required')
    kind=report['kind'];require(kind in ('direct_replica_calibration_observation','equal_direct_calibration_observation'),
        'unsupported calibration kind')
    run_id=report['run_id'];require(isinstance(run_id,str) and 1<=len(run_id)<=64 and run_id.strip() and owner['run_id']==run_id,
        'calibration identity mismatch')
    require(type(report['schema_version']) is int and report['schema_version']==1 and
        type(report['protocol_version']) is int and report['protocol_version']==2 and report['research_results'] is False,
        'invalid calibration header')
    is_equal=kind=='equal_direct_calibration_observation';flag=inputs.get('equal_direct')
    require(flag is None or type(flag) is bool,'invalid equal target flag')
    require(flag is True if is_equal else flag is not True,'calibration mode mismatch')
    require(type(inputs['seed']) is int and 0<=inputs['seed']<2**64 and type(inputs['vus']) is int and
        1<=inputs['vus']<=2048 and inputs['replica'] in equal.REPLICAS and inputs['target_mode'] in ('replica','fast'),
        'invalid calibration workload inputs')
    schedule=direct.build_load_schedule(inputs['rate'],inputs['seconds'],inputs['warmup'],inputs.get('connection_rate'))
    budget=direct.artifact_budget_bytes(inputs.get('artifact_budget_mib',256))
    manifest=reader.document('manifest.json')
    require(manifest.get('max_payload_bytes',256<<20)==budget,'calibration input/manifest byte budget mismatch')
    path_kind='direct_equal' if is_equal else 'direct_single';clock=report.get('clock_source')
    series,reference=_identity(reader,inputs,run_id,clock,path_kind)
    result=dict(run_id=run_id,path_kind=path_kind,N=4 if is_equal else 1,profile='delay',demand_mode=inputs['target_mode'],
        target_label='four_equal_targets' if is_equal else inputs['replica'],offered_rps=inputs['rate'],
        seed=inputs['seed'],warmup_seconds=inputs['warmup'],measurement_seconds=inputs['seconds'],
        connection_rate_rps=inputs.get('connection_rate'),clock_source=clock,series_key=series,
        input_inventory_sha256=hashlib.sha256(index_bytes(before)).hexdigest(),input_bytes=before['total_bytes'],inputs_sha256=reader.hashes['inputs.json'],
        status='unavailable',null_reason=None,reported_status=report['status'],reported_failure_reason=report.get('failure_reason'),
        measurement=None,generator_counts=None,source_verified=False,
        precision_verified=False,resource_enforcement_verified=False,qualified_capacity=False,research_results=False)
    if report['status']!='observed':result['null_reason']='calibration_report_not_observed'
    elif clock!=CLOCK_SOURCE:result['null_reason']='legacy_or_unqualified_clock_source'
    else:
        plan=reader.document('load-plan.json','load-plan')
        require(plan['run_id']==run_id and plan['workload_seed']==str(inputs['seed']) and plan['index_offset']==0 and
            plan['profile']=='delay' and plan['long_fraction']==0 and plan['response_bytes']==256 and
            plan['endpoint']==f"http://{inputs['replica']}:8080/v1/work" and
            plan['preallocated_vus']==plan['max_vus']==inputs['vus'] and
            all(plan[k]==v for k,v in schedule.items()),'calibration load plan/input mismatch')
        clients,summary,anchor=parse_stream(_blob(reader,'k6.stdout',128<<20))
        require(len(clients)<=200000 and anchor==reader.document('producer-monotonic-origin.json') and
            summary==reader.document('generator-summary.json') and report.get('producer_reference')==reference,
            'calibration producer/source mismatch')
        planned=sum(s['duration_ms']*s['target_rate_rps'] for s in schedule['stages'])//1000
        require(summary['planned']==planned,'calibration planned count mismatch')
        missing=object()
        for row,line in zip_longest(clients,reader.lines('client-events.jsonl'),fillvalue=missing):
            require(row is not missing and line is not missing and row==parse_document(line),'producer/client stream mismatch')
            require(row['request_id']==f"{run_id}:{row['work_index']}" and
                row['work_class']==expected_work_class(plan['workload_seed'],row['work_index'],plan['long_fraction']),
                'calibration work identity/class mismatch')
        if is_equal:
            require(reader.document('equal-targets.json')==equal.targets(),'calibration equal mapping mismatch')
            captured=reader.document('adapter-sources.json')
            require([e['path'] for e in captured['files']]==list(equal.SOURCES),'calibration adapter source closure')
            for entry in captured['files']:
                require(reader.hashes.get(entry['snapshot'])==entry['sha256'],'calibration source snapshot mismatch')
            streams={r:reader.rows(r+'.stdout') for r in equal.REPLICAS}
            fresh=equal.equal_summary(clients,streams,summary,run_id=run_id,warmup=inputs['warmup'],seconds=inputs['seconds'])
        else:
            fresh=direct.direct_summary(clients,reader.rows('replica.stdout'),summary,run_id=run_id,replica=inputs['replica'],
                warmup=inputs['warmup'],seconds=inputs['seconds'],include_spans=inputs['target_mode']=='fast',clock_source=clock)
        require(all(report.get(k)==v for k,v in fresh.items()),'cached calibration report differs from raw replay')
        result['generator_counts']={k:summary[k] for k in ('planned','actual','terminal','dropped_iterations')}
        if fresh['quality_verified']:
            result.update(status='calculated',measurement=fresh['measurement'])
        else:result.update(status='quality_invalid',null_reason=fresh['quality_reason'])
    require(calibration_inventory(root,max_bytes=max_bytes)==before,'calibration raw changed during analysis')
    return result
