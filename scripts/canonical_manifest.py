"""Immutable canonical envelope or explicit unsealed report; never invent facts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from scripts.artifact_retention import (inventory,index_bytes,source_file,copy_exact,publish_directory,
    sync_directory,safe_path,stream_hash,load_document,limits,MAX_FILES,MAX_BYTES)
from scripts.validate_contracts import require,validate_document
from scripts.verify_run import verify_run,RunReader,MAX_EVENTS,gate,read_receipt,monotonic_receipt,MONOTONIC_SOURCE

METADATA = {'verification.json','projection.json','seal-state.json'}
REQUIRED_GATES = ('integrity','execution','configuration','events','generator','timeline','physical','clock_binding',
                  'generator_input','app_runtime_collection','engine_collection','environment','source','runtime','resources',
                  'resource_coverage','precision','measurement_completion')
DOCUMENT_LIMIT = 8<<20


def encoded(value):
    raw=index_bytes(value)
    require(len(raw)<=DOCUMENT_LIMIT,'seal metadata bound')
    return raw


def projection(reader,report,index,*,job_resolution=None):
    c=reader.document('resolved-config.json','config')
    receipt=read_receipt(reader)
    mono=monotonic_receipt(receipt)
    resolution=reader.document('resolution.json')
    observations=report['observations']
    def optional(name): return reader.document(name) if name in reader.hashes else None
    env=optional('environment-before.json')
    engine=None if env is None else env['engine']
    source=observations.get('source_binding',{})
    committed=source.get('status')=='pass' and source.get('source_verified') is True
    candidate=resolution if resolution.get('job') is not None else job_resolution
    if job_resolution is not None:
        validate_document('job-resolution',job_resolution)
        require(all(job_resolution[k]==resolution[k] for k in ('config','load_plan','measurement_start_offset_ms','measurement_end_offset_ms')),
                'batch job/raw projection mismatch')
        require(resolution.get('job') is None or resolution==job_resolution,'standalone/batch job differs')
    job=None if candidate is None else candidate.get('job')
    if job is not None:
        validate_document('job-resolution',candidate)
        require(all(job[k]==c[k] for k in ('scenario','algorithm','variant','seeds')) and job['profile']==c['workload']['profile'],'manifest job/config mismatch')
    settings=optional('settings.json')
    images={} if settings is None else {s['service']:s['image_id'] for s in settings}
    require(settings is None or len(images)==len(settings),'manifest duplicate settings')
    versions={}
    if engine is not None:
        versions.update({'docker_'+k:v for k,v in engine['versions'].items()})
        versions['compose']=engine['compose_version']
    if env is not None and env['runner'] is not None: versions['runner_go']=env['runner']['go_version']
    summary=optional('generator-summary.json')
    if summary is not None:
        if mono:
            reference=reader.document('producer-reference.json','producer-monotonic-reference')
            versions.update(generator_clock_module=summary['clock_module'],generator_go=summary['go_version'],
                            k6_sdk_base_commit=reference['base_k6_commit'])
        else: versions['k6']=summary['k6_version']
    model=None if engine is None else engine['cpu_model']
    if 'runtime-probes.jsonl' in reader.hashes:
        models={p['observation']['cpu_model'] for p in reader.rows('runtime-probes.jsonl') if p['observation'] is not None and p['observation']['cpu_model'] is not None}
        require(len(models)<=1,'manifest ambiguous engine CPU model')
        if model is None and models: model=next(iter(models))
    network=None
    spec=optional('compose.json')
    if spec is not None and settings is not None:
        for s in settings:
            expected={spec['networks'][n]['name'] for n in spec['services'][s['service']]['networks']}
            require(set(s['networks'])==expected,'manifest observed network membership mismatch')
        network='owned-compose-networks['+','.join(sorted(spec['networks']))+']'
    environment=dict(os=None if engine is None else engine['os'],kernel=None if engine is None else engine['kernel'],
        architecture=None if engine is None else engine['versions']['server_goarch'],cpu_model=model,
        logical_cpus=None if engine is None else engine['logical_cpus'],ram_bytes=None if engine is None else engine['ram_bytes'],
        virtualization=None if engine is None else engine['virtualization'],network_mode=network,
        power_plan=None if engine is None else engine['power_plan'],resource_config=c['resources'])
    precision=observations.get('precision')
    clocks={key:dict(source=name,resolution_ns=None,error_bound_ns=None,evidence=None) for key,name in
            [('full_call_clock','client full_call_duration_ns'),('native_clock','k6 native_http_duration_ns')]}
    if mono:
        clocks['full_call_clock']['source']=MONOTONIC_SOURCE
        clocks['native_clock']['source']='custom k6 native HTTP wall duration; precision unverified'
    if precision is not None:
        for key in clocks: clocks[key]=precision[key].copy()
    start,end=resolution['measurement_start_offset_ms']*10**6,resolution['measurement_end_offset_ms']*10**6
    fields=dict(schema_version=1,protocol_version=2,run_id=receipt['run_id'],experiment_id=c['experiment_id'],algorithm=c['algorithm'],variant=c['variant'],
        scenario=c['scenario'],series=None if job is None else job['series'],block_id=None if job is None else job['block'],status='valid',
        start_utc=receipt['start_utc'],end_utc=receipt['end_utc'],commit=source.get('commit') if committed else None,dirty=False if committed else None,
        config_sha256=hashlib.sha256(reader.bytes('resolved-config.json').rstrip(b'\n')).hexdigest(),seeds=c['seeds'],versions=versions,images=images,environment=environment,
        phases=dict(warmup_start_ns=0,measurement_start_ns=start,measurement_end_ns=end,drain_end_ns=end+resolution['load_plan']['graceful_stop_ms']*10**6),
        workload=c['workload'],exclusions=[],artifact_sha256={'payload/'+e['path']:e['sha256'] for e in index['files']},**clocks,
        fault_uncertainty_ns=None if precision is None else precision.get('fault_uncertainty_ns'),precision_evidence=None if precision is None else precision.get('precision_evidence'))
    blockers=[name+':'+report['gates'].get(name,{}).get('status','missing') for name in REQUIRED_GATES if report['gates'].get(name,{}).get('status')!='pass']
    blockers.extend(name+':'+v.get('status','invalid') for name,v in report['gates'].items() if name not in REQUIRED_GATES and v.get('status')!='pass')
    if not committed: blockers.append('committed_source_unavailable')
    if job is None: blockers.append('job_identity_unavailable')
    if precision is None: blockers.append('precision_projection_unavailable')
    for key in ('os','kernel','architecture','cpu_model','logical_cpus','ram_bytes','virtualization','network_mode'):
        if environment[key] is None: blockers.append('environment.'+key+':unavailable')
    if committed:
        require(source['run_id']==receipt['run_id'] and source['run_inventory_sha256']==report['input_inventory_sha256'],'manifest source/report binding')
    if not blockers: validate_document('manifest',fields)
    return dict(schema_version=1,protocol_version=2,kind='canonical_manifest_projection',run_id=receipt['run_id'],
                status='blocked' if blockers else 'ready',blockers=sorted(set(blockers)),fields=fields,research_results=False)


def write_file(path,raw):
    require(len(raw)<=DOCUMENT_LIMIT,'seal metadata bound')
    descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(descriptor,'wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def checksum_bytes(hashes):
    raw=''.join(digest+'  '+name+'\n' for name,digest in sorted(hashes.items())).encode()
    require(len(raw)<=DOCUMENT_LIMIT,'seal checksum bound')
    return raw


def publish_envelope(root,destination,index,report,projected,*,max_files=MAX_FILES,max_bytes=MAX_BYTES,source_guard=None):
    root,destination=Path(root).absolute(),Path(destination).absolute()
    require(not destination.exists() and not destination.is_symlink() and not destination.resolve().is_relative_to(root.resolve()),'seal destination exists/inside source')
    ready=projected['status']=='ready'
    state=dict(schema_version=1,protocol_version=2,kind='canonical_run_seal',run_id=projected['run_id'],status='sealed' if ready else 'unsealed',sealed=ready,
               source_inventory_sha256=hashlib.sha256(index_bytes(index)).hexdigest(),blockers=projected['blockers'],
               scientific_eligibility_verified=False,research_results=False,h1_eligible=False,h2_eligible=False)
    with tempfile.TemporaryDirectory(prefix='.arr-seal-',dir=destination.parent) as temporary:
        stage=Path(temporary)/'envelope'; stage.mkdir(mode=0o700)
        hashes={}
        for name,value in [('verification.json',report),('projection.json',projected),('seal-state.json',state)]:
            raw=encoded(value); write_file(stage/name,raw); hashes[name]=hashlib.sha256(raw).hexdigest()
        if ready:
            validate_document('manifest',projected['fields'])
            payload=stage/'payload'; payload.mkdir(mode=0o700)
            for entry in index['files']:
                name=entry['path']; safe_path(name)
                target=payload/name; target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                with source_file(root/name) as source:
                    descriptor=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                    with os.fdopen(descriptor,'wb') as output:
                        copy_exact(source,output,entry['bytes']); output.flush(); os.fsync(output.fileno())
                hashes['payload/'+name]=entry['sha256']
            require(inventory(payload,max_files=max_files,max_bytes=max_bytes)==index,'sealed payload copy mismatch')
            raw=encoded(projected['fields']); write_file(stage/'manifest.json',raw); hashes['manifest.json']=hashlib.sha256(raw).hexdigest()
        write_file(stage/'checksums.sha256',checksum_bytes(hashes))
        require(inventory(root,max_files=max_files,max_bytes=max_bytes)==index,'source changed during seal')
        verify_envelope(stage,max_files=max_files,max_bytes=max_bytes)
        for directory,_,_ in os.walk(stage,topdown=False): sync_directory(directory)
        if source_guard is not None: source_guard()
        publish_directory(stage,destination); sync_directory(destination.parent)
    return state


def seal_run(root,destination,*,source_evidence=None,max_events=MAX_EVENTS,max_files=MAX_FILES,max_bytes=MAX_BYTES):
    return _materialize_run(root,destination,source_evidence=source_evidence,max_events=max_events,max_files=max_files,max_bytes=max_bytes)


def _materialize_run(root,destination,*,source_evidence=None,max_events=MAX_EVENTS,max_files=MAX_FILES,max_bytes=MAX_BYTES,
                     job_resolution=None,batch_binding=None,extra_gates=None,source_guard=None):
    root,destination=Path(root).absolute(),Path(destination).absolute()
    require(not destination.exists() and not destination.is_symlink() and not destination.resolve().is_relative_to(root.resolve()),'seal destination exists/inside source')
    before=inventory(root,max_files=max_files,max_bytes=max_bytes)
    report=verify_run(root,max_events=max_events,max_files=max_files,max_bytes=max_bytes,source_evidence=source_evidence)
    require(report['input_inventory_sha256']==hashlib.sha256(index_bytes(before)).hexdigest(),'seal verification inventory mismatch')
    if batch_binding is not None: report['observations']['batch_binding']=batch_binding
    if extra_gates is not None: report['gates'].update(extra_gates)
    reader=RunReader(root,{e['path']:e['sha256'] for e in before['files']},max_events)
    try:
        projected=projection(reader,report,before,job_resolution=job_resolution)
    except (ValueError,KeyError,TypeError,UnicodeError,RecursionError):
        # Failed optional captures are evidence of an unsealed run, not a
        # reason to invent fields or lose the already verified diagnostic.
        blockers=['manifest_projection_input_invalid']+[name+':'+value.get('status','invalid') for name,value in report['gates'].items() if value.get('status')!='pass']
        projected=dict(schema_version=1,protocol_version=2,kind='canonical_manifest_projection',run_id=report['run_id'],status='blocked',
                       blockers=sorted(set(blockers)),fields={'run_id':report['run_id']},research_results=False)
    return publish_envelope(root,destination,before,report,projected,max_files=max_files,max_bytes=max_bytes,source_guard=source_guard)


def seal_batch_run(batch_root,run_id,destination,*,recorded_root=None,canonical_plan=None,source_evidence=None,registration_evidence_root=None,compiler_evidence=None,
                   max_events=MAX_EVENTS,max_files=MAX_FILES,max_bytes=MAX_BYTES):
    from scripts.batch_verification import verify_batch,plan_bytes_for_report,registration_guard_for_report
    from scripts.compiler_provenance import disjoint_destination,compiler_guard_for_report
    batch_root,destination=Path(batch_root).absolute(),Path(destination).absolute()
    require(isinstance(run_id,str) and re.fullmatch('br_[0-9a-f]{32}',run_id),'invalid batch run ID')
    require(not destination.exists() and not destination.is_symlink() and not destination.resolve().is_relative_to(batch_root.resolve()),
            'batch seal destination exists/inside source')
    disjoint_destination(destination,compiler_evidence)
    if registration_evidence_root is not None:
        evidence_root=Path(registration_evidence_root).resolve();resolved_destination=destination.resolve()
        require(not resolved_destination.is_relative_to(evidence_root) and not evidence_root.is_relative_to(resolved_destination),
                'seal destination overlaps registration evidence')
    batch=verify_batch(batch_root,recorded_root=recorded_root,canonical_plan=canonical_plan,source_evidence=source_evidence,
                       registration_evidence_root=registration_evidence_root,compiler_evidence=compiler_evidence,
                       max_events=max_events,max_files=max_files,max_bytes=max_bytes)
    require(run_id in batch['runs'] and 'input_inventory_sha256' in batch,'run absent from audited batch assignments')
    entry=batch['runs'][run_id]
    attempts=[a for a in batch['attempts'] if a['block_index']==entry['block_index']]
    attempt=next(a for a in attempts if a['attempt']==entry['attempt'])
    trusted=all(batch['gates'][k]['status']=='pass' for k in ('integrity','schedule','ledger','canonical_plan_binding')) and \
        entry.get('binding',{}).get('status')=='pass' and entry['receipt_sha256'] is not None
    candidate=entry['canonical_job'] if trusted else None
    extra={ 'batch_'+target:batch['gates'][source] for target,source in
        [('schedule','schedule'),('ledger','ledger'),('run_binding','run_binding'),('canonical_plan','canonical_plan_binding'),
         ('prepared_inputs','prepared_inputs'),('registration_inputs','registration_inputs'),
         ('registration_reference_integrity','registration_reference_integrity'),('compiler_reproduction','compiler_reproduction'),
         ('compiler_run_source_alignment','compiler_run_source_alignment'),('plan_provenance','plan_provenance')] }
    extra['batch_job_binding']=gate('pass') if candidate is not None else gate('unknown','canonical_identity_not_bound')
    extra['batch_attempt']=gate('pass') if attempt['state']=='observed' else gate('fail','attempt_not_observed')
    exclusions=any(job.get('verdict',{}).get('kind')=='external_invalid' for a in attempts for job in a['jobs'])
    extra['batch_exclusion_evidence']=gate('unknown','external_exclusion_requires_independent_evidence') if exclusions else gate('pass')
    quality=[]
    for slot in attempt['jobs']:
        value=batch['runs'].get(slot['run_id'],{}).get('verification')
        if value is not None: quality.extend(g['status'] for g in value['gates'].values())
        else: quality.append('unknown')
    status='fail' if 'fail' in quality else 'unknown' if not quality or 'unknown' in quality else 'pass'
    extra['batch_attempt_quality']=gate(status,*([] if status=='pass' else ['paired_attempt_quality_not_verified']))
    binding=dict(schema_version=1,protocol_version=2,kind='fresh_batch_job_binding',batch_id=batch['batch_id'],run_id=run_id,
        batch_inventory_sha256=batch['input_inventory_sha256'],schedule_sha256=batch['schedule_sha256'],
        receipt_sha256=entry['receipt_sha256'],frozen_plan_sha256=batch['frozen_plan_sha256'],
        prepared_inputs_sha256=batch.get('prepared_inputs_sha256'),block_index=entry['block_index'],attempt=entry['attempt'],
        registration_reference_observation=batch.get('registration_reference_observation'),
        compiler_reproduction_observation=batch.get('compiler_reproduction_observation'),
        job_index=entry['job_index'],attempt_state=attempt['state'],canonical_identity_bound=candidate is not None,
        canonical_job=candidate,research_results=False)
    def guard():
        current=inventory(batch_root,max_files=max_files,max_bytes=max_bytes,verify_receipts=False)
        require(hashlib.sha256(index_bytes(current)).hexdigest()==batch['input_inventory_sha256'],'batch changed during canonical materialization')
        if batch['frozen_plan_sha256'] is not None: plan_bytes_for_report(batch_root,batch,canonical_plan)
        registration_guard_for_report(batch_root,batch,registration_evidence_root,max_files=max_files,max_bytes=max_bytes)
        compiler_guard_for_report(batch,compiler_evidence)
    return _materialize_run(batch_root/'runs'/run_id,destination,source_evidence=source_evidence,max_events=max_events,
        max_files=max_files,max_bytes=max_bytes,job_resolution=candidate,batch_binding=binding,extra_gates=extra,source_guard=guard)


def verify_envelope(root,*,max_files=MAX_FILES,max_bytes=MAX_BYTES):
    limits(max_files,max_bytes)
    root=Path(root).absolute()
    require(root.is_dir() and not root.is_symlink() and not getattr(root.lstat(),'st_file_attributes',0)&0x400,'unsafe seal root')
    documents={}
    def document(name):
        if name in documents: return documents[name][1]
        with source_file(root/name) as stream: raw=stream.read(DOCUMENT_LIMIT+1)
        require(len(raw)<=DOCUMENT_LIMIT,'seal document bound')
        value=load_document(raw.decode('utf-8'))
        documents[name]=(hashlib.sha256(raw).hexdigest(),value)
        return value
    state,projected,report=(document(n) for n in ('seal-state.json','projection.json','verification.json'))
    require(set(state)==set('schema_version protocol_version kind run_id status sealed source_inventory_sha256 blockers scientific_eligibility_verified research_results h1_eligible h2_eligible'.split()) and
            type(state['schema_version']) is int and state['schema_version']==1 and type(state['protocol_version']) is int and state['protocol_version']==2 and state['kind']=='canonical_run_seal' and
            state['sealed'] is (state['status']=='sealed') and state['status'] in ('sealed','unsealed') and
            all(state[k] is False for k in ('scientific_eligibility_verified','research_results','h1_eligible','h2_eligible')),'invalid seal state')
    require(isinstance(projected,dict) and set(projected)==set('schema_version protocol_version kind run_id status blockers fields research_results'.split()) and
            type(projected['schema_version']) is int and projected['schema_version']==1 and type(projected['protocol_version']) is int and projected['protocol_version']==2 and
            isinstance(report,dict) and type(report.get('schema_version')) is int and report['schema_version']==1 and
            type(report.get('protocol_version')) is int and report['protocol_version']==2 and report.get('kind')=='observed_run_verification' and
            all(report.get(k) is False for k in ('research_results','h1_eligible','h2_eligible')) and isinstance(report.get('gates'),dict) and
            projected['kind']=='canonical_manifest_projection' and projected['status'] in ('blocked','ready') and isinstance(projected['fields'],dict) and
            isinstance(projected['blockers'],list) and all(isinstance(v,str) and 0<len(v)<=2048 for v in projected['blockers']) and
            projected['blockers']==sorted(set(projected['blockers'])) and projected['research_results'] is False and state['run_id']==projected['run_id']==report.get('run_id')==projected['fields'].get('run_id') and
            state['source_inventory_sha256']==report['input_inventory_sha256'] and re.fullmatch('[0-9a-f]{64}',state['source_inventory_sha256']) and
            state['blockers']==projected['blockers'] and (projected['status']=='ready') is state['sealed'] and bool(state['blockers']) is not state['sealed'],'seal/projection/report mismatch')
    expected=set(METADATA)|{'checksums.sha256'}|({'payload','manifest.json'} if state['sealed'] else set())
    require({p.name for p in root.iterdir()}==expected,'unexpected/missing seal member')
    hashes={}
    for name in METADATA|({'manifest.json'} if state['sealed'] else set()):
        document(name)
        with source_file(root/name) as stream: _,hashes[name]=stream_hash(stream,name,DOCUMENT_LIMIT)
        require(hashes[name]==documents[name][0],'seal metadata changed while verifying')
    if state['sealed']:
        manifest=document('manifest.json'); validate_document('manifest',manifest)
        raw=inventory(root/'payload',max_files=max_files,max_bytes=max_bytes)
        require(hashlib.sha256(index_bytes(raw)).hexdigest()==state['source_inventory_sha256'],'sealed payload inventory mismatch')
        payload_hashes={'payload/'+e['path']:e['sha256'] for e in raw['files']}
        require(manifest==projected['fields'] and manifest['artifact_sha256']==payload_hashes and manifest['status']=='valid' and
                all(report['gates'].get(k,{}).get('status')=='pass' for k in REQUIRED_GATES),'canonical manifest mismatch/invalid gates')
        hashes.update(payload_hashes)
    with source_file(root/'checksums.sha256') as stream: raw=stream.read(DOCUMENT_LIMIT+1)
    require(len(raw)<=DOCUMENT_LIMIT and raw==checksum_bytes(hashes),'seal checksums mismatch')
    return dict(status=state['status'],kind='canonical_envelope_verification',scope='storage_integrity_only',files=len(hashes)+1,
                scientific_eligibility_verified=False,research_results=False)


def main():
    from scripts.compiler_provenance import add_compiler_arguments,compiler_options
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=('seal','seal-batch','verify')); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path)
    p.add_argument('--run-id');p.add_argument('--recorded-root');p.add_argument('--canonical-plan',type=Path)
    p.add_argument('--registration-evidence-root',type=Path)
    add_compiler_arguments(p)
    p.add_argument('--max-files',type=int,default=MAX_FILES); p.add_argument('--max-bytes',type=int,default=MAX_BYTES); p.add_argument('--max-events',type=int,default=MAX_EVENTS)
    for name in ('build','binary','runner'): p.add_argument('--source-'+name+'-root',type=Path)
    p.add_argument('--source-repo',type=Path,default=Path.cwd()); p.add_argument('--source-go',default='go')
    from scripts.source_options import add_sdk_arguments,attach_sdk
    add_sdk_arguments(p)
    a=p.parse_args(); roots=[a.source_build_root,a.source_binary_root,a.source_runner_root]
    compiler=compiler_options(a,p)
    if any(r is not None for r in roots) and not all(r is not None for r in roots): p.error('all source roots required together')
    evidence=None if roots[0] is None else dict(repo=a.source_repo,build_root=roots[0],binary_root=roots[1],runner_root=roots[2],go=a.source_go)
    evidence=attach_sdk(a,p,evidence)
    if a.operation=='verify':
        if a.output is not None or any(r is not None for r in roots) or a.run_id is not None or a.recorded_root is not None or a.canonical_plan is not None or a.registration_evidence_root is not None or compiler is not None:
            p.error('verify is storage-only; source revalidation uses scripts.verify_run')
        result=verify_envelope(a.input,max_files=a.max_files,max_bytes=a.max_bytes)
    else:
        if a.output is None: p.error('--output required')
        options=dict(source_evidence=evidence,max_events=a.max_events,max_files=a.max_files,max_bytes=a.max_bytes)
        if a.operation=='seal-batch':
            if a.run_id is None: p.error('--run-id required for seal-batch')
            result=seal_batch_run(a.input,a.run_id,a.output,recorded_root=a.recorded_root,canonical_plan=a.canonical_plan,
                                  registration_evidence_root=a.registration_evidence_root,compiler_evidence=compiler,**options)
        else:
            if a.run_id is not None or a.recorded_root is not None or a.canonical_plan is not None or a.registration_evidence_root is not None or compiler is not None: p.error('batch options require seal-batch')
            result=seal_run(a.input,a.output,**options)
    print(json.dumps(result,sort_keys=True,ensure_ascii=False))
    return 0 if a.operation=='verify' or result['status']=='sealed' else 1


if __name__=='__main__':
    try: raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError):
        print('canonical-manifest: IO/contract/budget/publication failure',file=sys.stderr); raise SystemExit(1)
