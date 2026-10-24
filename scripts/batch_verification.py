"""Bounded serial batch audit and immutable attempt index; never scientific eligibility."""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import sys
import tempfile

from jsonschema import Draft202012Validator
from scripts.artifact_retention import inventory, index_bytes, source_file, publish_directory, sync_directory, SECRET, secret_name
from scripts.validate_contracts import require, validate_document, schema_registry
from scripts.verify_run import RunReader, verify_run, verify_configuration, parse_document, gate, MAX_EVENTS

DOCUMENT_BYTES = 8 << 20
INDEX_BYTES = 64 << 20
BASE_FILES = {'execution-receipt.json','batch-schedule.json','batch-ledger.jsonl'}
ROOT_FILES = BASE_FILES|{'batch-inputs.json','producer-reference.json'}
ERRORS = (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError)
SCHEDULE_KEYS = set('schema_version protocol_version kind execution_authorized research_results plan blocks template_sha256 limits max_block_attempts runs worst_run_attempts worst_wall_ms worst_artifact_bytes metadata_reserve_bytes'.split())
RECEIPT_KEYS = set('schema_version protocol_version kind batch_id status schedule_sha256 runs_attempted blocks_observed external_invalid_attempts failure_reason artifact_sha256 artifact_io_success research_results h1_eligible h2_eligible'.split())
LEDGER_KEYS = set('schema_version protocol_version batch_id phase block_index attempt job_index assignment run_id verdict receipt_sha256 failure_reason'.split())
ASSIGNMENT_KEYS = set('block_index attempt job_index run_id project directory resolution canonical_job limits'.split())


def closed(value, keys): require(isinstance(value,dict) and set(value)==keys,'closed DTO mismatch')
def integer(value,lo,hi): require(type(value) is int and lo<=value<=hi,'integer outside bound')
def sha(value): require(isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value),'invalid SHA256')
def encoded(value): return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def header(value):
    require(isinstance(value,dict) and type(value.get('schema_version')) is int and value['schema_version']==1 and
            type(value.get('protocol_version')) is int and value['protocol_version']==2,'unsupported versions')


class BatchReader(RunReader):
    def bytes(self,name):
        require(name in self.hashes,'unhashed batch document')
        with source_file(self.root/name) as source: raw=source.read(DOCUMENT_BYTES+1)
        require(len(raw)<=DOCUMENT_BYTES and hashlib.sha256(raw).hexdigest()==self.hashes[name],'batch document bound/hash')
        return raw


class ResolutionReader:
    def __init__(self,resolution): self.resolution=resolution
    def document(self,name,schema=None):
        value={'resolution.json':self.resolution,'resolved-config.json':self.resolution['config'],
               'load-plan.json':self.resolution['load_plan']}[name]
        if schema: validate_document(schema,value)
        return value


def validate_resolution(resolution):
    require(isinstance(resolution,dict),'invalid resolution')
    header(resolution)
    start,end=resolution['measurement_start_offset_ms'],resolution['measurement_end_offset_ms']
    integer(start,0,86400000);integer(end,start+1,86400000+600000)
    return verify_configuration(ResolutionReader(resolution),dict(run_id=resolution['load_plan']['run_id'],
        measurement_duration_ms=end-start),check_input_copies=False)


def fragment(field,value):
    validator=Draft202012Validator({'$ref':'urn:adaptive-request-routing:schema:1:job-resolution#/properties/'+field},registry=schema_registry())
    require(not any(validator.iter_errors(value)),'invalid canonical '+field)


def validate_schedule(schedule):
    captured=isinstance(schedule,dict) and bool({'inputs_sha256','inputs_bytes'}&schedule.keys())
    closed(schedule,SCHEDULE_KEYS|({'inputs_sha256','inputs_bytes'} if captured else set()));header(schedule)
    fixture=schedule['kind']=='functional_fixture_batch_schedule'
    require(fixture or schedule['kind']=='protocol2_batch_schedule','invalid schedule kind')
    if captured:
        require(not fixture,'functional fixture cannot impersonate prepared inputs')
        sha(schedule['inputs_sha256']);integer(schedule['inputs_bytes'],1,DOCUMENT_BYTES)
    require(schedule['execution_authorized'] is False and schedule['research_results'] is False,'schedule authorization fabricated')
    require(type(schedule['max_block_attempts']) is int and schedule['max_block_attempts']==2,'invalid attempt limit')
    limits=schedule['limits']
    closed(limits,{'run_timeout_ms','cleanup_timeout_ms','per_run_artifact_bytes','wall_budget_ms','artifact_budget_bytes'})
    for name,lo,hi in [('run_timeout_ms',1,900000),('cleanup_timeout_ms',1,300000),('per_run_artifact_bytes',65536,1<<40),
                       ('wall_budget_ms',1,90*86400000),('artifact_budget_bytes',65536,1<<40)]: integer(limits[name],lo,hi)
    require(isinstance(schedule['plan'],dict),'missing plan binding')
    if fixture:
        expected=dict(kind='',preliminary=False,primary_blocks=0,warmup_seconds=0,drain_seconds=0,cooldown_seconds=schedule['plan'].get('cooldown_seconds'),
            schedule_order_seed=0,order_algorithm='',registration_sha256='',e09_rates=None,e09_source=None)
        require(schedule['plan']==expected,'fixture plan cannot impersonate canonical plan')
        integer(schedule['plan']['cooldown_seconds'],0,60)
        require(schedule['template_sha256']=={},'fixture template provenance fabricated')
    else:
        fragment('plan',schedule['plan'])
        require(isinstance(schedule['template_sha256'],dict) and 1<=len(schedule['template_sha256'])<=2,'missing template hashes')
        for profile,digest in schedule['template_sha256'].items():
            require(profile in ('delay','cpu'),'unknown template profile');sha(digest)
    blocks=schedule['blocks'];require(isinstance(blocks,list) and 1<=len(blocks)<=(16 if fixture else 1024),'invalid block count')
    runs=0;selections=set();keys=set()
    for bi,block in enumerate(blocks):
        closed(block,{'selection','jobs','functional_runs'} if fixture else {'selection','jobs'})
        selection=block['selection'];closed(selection,{'cell_key','block'})
        require(isinstance(selection['cell_key'],str) and 0<len(selection['cell_key'])<=256,'invalid selection')
        integer(selection['block'],1,2020)
        key=selection['cell_key'],selection['block'];require(key not in selections,'duplicate block selection');selections.add(key)
        require(isinstance(block['jobs'],list),'invalid jobs')
        if fixture:
            require(selection==dict(cell_key='functional_fixture',block=bi+1) and block['jobs']==[],'invalid fixture selection/jobs')
            require(isinstance(block['functional_runs'],list) and 1<=len(block['functional_runs'])<=32,'invalid fixture runs')
            for resolution in block['functional_runs']:
                _,load,start,end=validate_resolution(resolution)
                require(resolution['kind']=='protocol2_load_resolution' and load['endpoint']=='http://router:8080/v1/work' and
                    start<=30000 and end-start<=60000 and end+load['graceful_stop_ms']<=limits['run_timeout_ms'],'invalid functional phase/endpoint')
            runs+=len(block['functional_runs'])
        else:
            require(1<=len(block['jobs'])<=11,'invalid canonical group size')
            for ji,job in enumerate(block['jobs']):
                fragment('job',job)
                require((job['cell_key'],job['block'])==key and job['position']==ji and job['plan_key'] not in keys and
                        job['profile'] in schedule['template_sha256'],'job/selection/order mismatch')
                keys.add(job['plan_key'])
            runs+=len(block['jobs'])
    require(not fixture or runs<=32,'functional run limit')
    integer(schedule['runs'],1,11264);integer(schedule['worst_run_attempts'],2,22528)
    require(schedule['runs']==runs and schedule['worst_run_attempts']==runs*2,'run budget count mismatch')
    per_run=limits['run_timeout_ms']+2*limits['cleanup_timeout_ms']+30000+schedule['plan']['cooldown_seconds']*1000
    integer(schedule['worst_wall_ms'],1,90*86400000)
    require(schedule['worst_wall_ms']==runs*2*per_run<=limits['wall_budget_ms'],'wall budget mismatch')
    integer(schedule['metadata_reserve_bytes'],65536,1<<40);integer(schedule['worst_artifact_bytes'],65536,1<<40)
    require(schedule['metadata_reserve_bytes']>=65536+runs*2*73728+2*schedule.get('inputs_bytes',0) and schedule['worst_artifact_bytes']==
            runs*2*limits['per_run_artifact_bytes']+schedule['metadata_reserve_bytes']<=limits['artifact_budget_bytes'],'artifact budget mismatch')
    return fixture


def validate_receipt(receipt,reader):
    require(isinstance(receipt,dict),'batch receipt object required')
    mono=receipt.get('kind')=='functional_monotonic_batch_execution'
    closed(receipt,RECEIPT_KEYS|({'clock_source'} if mono else set()));header(receipt)
    require(receipt['kind'] in ('functional_batch_execution','functional_monotonic_batch_execution') and
            receipt['status'] in ('completed','aborted','invalid','invalid_limit'),'invalid batch receipt')
    if mono: validate_document('batch-monotonic-execution',receipt)
    else: require('producer-reference.json' not in reader.hashes,'SDK reference in stock batch')
    require(isinstance(receipt['batch_id'],str) and 0<len(receipt['batch_id'])<=64 and receipt['batch_id'].strip(),'invalid batch identity')
    for name in ('research_results','h1_eligible','h2_eligible'): require(receipt[name] is False,'batch fabricated eligibility')
    require(type(receipt['artifact_io_success']) is bool,'invalid IO flag')
    reason={'completed':None,'aborted':'parent_canceled','invalid':'execution_failed','invalid_limit':'two_external_invalid_attempts'}[receipt['status']]
    require(receipt['failure_reason']==reason,'receipt status/reason mismatch')
    require(receipt['status']!='completed' or receipt['artifact_io_success'],'completed with IO failure')
    allowed=ROOT_FILES-{'execution-receipt.json'}- (set() if mono else {'producer-reference.json'})
    require(isinstance(receipt['artifact_sha256'],dict) and set(receipt['artifact_sha256'])<=allowed,'unsupported batch hashes')
    if receipt['status'] in ('completed','invalid_limit'):
        require(BASE_FILES-{'execution-receipt.json'}<=set(receipt['artifact_sha256']),'incomplete batch hashes')
    for name,digest in receipt['artifact_sha256'].items(): sha(digest);require(reader.hashes.get(name)==digest,'batch hash mismatch')
    require(receipt['schedule_sha256']==reader.hashes.get('batch-schedule.json',''),'schedule binding mismatch')
    for name in ('runs_attempted','blocks_observed','external_invalid_attempts'): integer(receipt[name],0,22528)


def audit_prepared_inputs(reader,schedule,receipt,report):
    from scripts.prepared_inputs import inspect_prepared_inputs
    captured='inputs_sha256' in schedule
    present='batch-inputs.json' in reader.hashes
    if not captured and not present: return gate('unknown','legacy_without_prepared_input_capture')
    require(captured and present and schedule['kind']=='protocol2_batch_schedule','incomplete prepared input capture')
    raw=reader.bytes('batch-inputs.json')
    require(len(raw)==schedule['inputs_bytes'] and hashlib.sha256(raw).hexdigest()==schedule['inputs_sha256']==
            receipt['artifact_sha256'].get('batch-inputs.json'),'prepared input descriptor/hash mismatch')
    captured=reader.document('batch-inputs.json','batch-inputs')
    plan,templates,registered=inspect_prepared_inputs(captured,schedule)
    report['prepared_inputs_sha256']=schedule['inputs_sha256']
    report['gates']['registration_inputs']=registered
    return plan,templates


def bound_plan(reader,schedule,plan_path,report,captured=None):
    if schedule['kind']=='functional_fixture_batch_schedule':
        require(plan_path is None,'functional fixture cannot bind canonical plan')
        return gate('unknown','functional_fixture_without_canonical_plan')
    if plan_path is None:
        if captured is None: return gate('unknown','separate_frozen_plan_unavailable')
        raw=captured[0];report['frozen_plan_origin']='captured'
    else:
        with source_file(Path(plan_path)) as source: raw=source.read(DOCUMENT_BYTES+1)
        report['frozen_plan_origin']='external'
    require(len(raw)<=DOCUMENT_BYTES,'frozen plan bound')
    require(SECRET.search(raw) is None,'credential pattern in frozen plan')
    report['frozen_plan_sha256']=hashlib.sha256(raw).hexdigest()
    plan=parse_document(raw.decode('utf-8'));header(plan)
    if captured is not None: require(plan==parse_document(captured[0].decode('utf-8')),'external/captured plan differs')
    closed(plan,set('schema_version protocol_version kind preliminary e09_rates e09_source registration_sha256 primary_blocks warmup_seconds drain_seconds cooldown_seconds schedule_order_seed order_algorithm workload_runs series_counts measurement_seconds phase_seconds workload_budget_seconds e10_extra reproduction_extra excluded_costs unverified_prerequisites jobs'.split()))
    require(all(plan.get(key)==value for key,value in schedule['plan'].items()),'separate plan binding mismatch')
    jobs=plan['jobs'];require(isinstance(jobs,list) and 1<=len(jobs)<=11264,'frozen plan jobs bound')
    groups=[];seen=set()
    for job in jobs:
        fragment('job',job);require(job['plan_key'] not in seen,'duplicate plan key');seen.add(job['plan_key'])
        key=job['cell_key'],job['block']
        if not groups or groups[-1][0]!=key: groups.append((key,[]))
        groups[-1][1].append(job)
    require(len(jobs)==plan['workload_runs']==(468 if plan['primary_blocks']==10 else 738),'incomplete protocol plan')
    counts={}
    for job in jobs: counts[job['series']]=counts.get(job['series'],0)+1
    require(counts==plan['series_counts'] and plan['measurement_seconds']==sum(j['measurement_seconds'] for j in jobs) and
        plan['phase_seconds']==len(jobs)*sum(plan[key] for key in ('warmup_seconds','drain_seconds','cooldown_seconds')) and
        plan['workload_budget_seconds']==plan['phase_seconds']+plan['measurement_seconds'],'frozen plan totals mismatch')
    require(len({key for key,_ in groups})==len(groups),'noncontiguous plan group')
    selected={(b['selection']['cell_key'],b['selection']['block']) for b in schedule['blocks']}
    expected=[group for key,group in groups if key in selected]
    require(expected==[b['jobs'] for b in schedule['blocks']],'incomplete/reordered canonical groups')
    return gate('pass')


def recorded_path(text):
    require(isinstance(text,str) and 0<len(text)<=4096 and not any(c in text for c in '\x00\r\n'),'invalid recorded root')
    path=PureWindowsPath(text) if re.match(r'^[A-Za-z]:[\\/]',text) else PurePosixPath(text)
    require(path.is_absolute() and '..' not in path.parts and (not isinstance(path,PurePosixPath) or '\\' not in text),'invalid recorded absolute path')
    return path


def audit_ledger(reader,schedule,receipt,root,recorded_root,report,assignments,templates=None):
    blocks=schedule['blocks'];fixture=schedule['kind']=='functional_fixture_batch_schedule'
    attempts=report['attempts'];projects=set()
    for bi,block in enumerate(blocks):
        count=len(block['functional_runs'] if fixture else block['jobs'])
        for attempt in (1,2): attempts.append(dict(block_index=bi,attempt=attempt,state='not_started',analysis_selected=False,
            jobs=[dict(job_index=ji,state='scheduled_unassigned',run_id=None) for ji in range(count)]))
    bi,attempt,ji=0,1,0;mode='run';external=False;pending=None;finished=observed=invalid=0;terminal=None
    original_root=recorded_path(recorded_root if recorded_root is not None else str(root))
    if 'batch-ledger.jsonl' not in reader.hashes:
        require(receipt['status'] in ('invalid','aborted') and receipt['runs_attempted']==receipt['blocks_observed']==receipt['external_invalid_attempts']==0,
                'missing ledger with dispatched runs')
    for raw in reader.lines('batch-ledger.jsonl') if 'batch-ledger.jsonl' in reader.hashes else ():
        row=parse_document(raw);closed(row,LEDGER_KEYS);header(row)
        require(len(raw.encode('utf-8'))+1<=(65536 if row['phase']=='assigned' else 4096),'ledger row exceeds producer bound')
        require(row['batch_id']==receipt['batch_id'] and mode!='terminal' and bi<len(blocks),'foreign/after-terminal ledger')
        phase=row['phase'];integer(row['block_index'],0,len(blocks)-1);integer(row['attempt'],1,2);integer(row['job_index'],-1,31)
        expected_ji=-1 if phase=='block_attempt_finished' else ji
        require((row['block_index'],row['attempt'],row['job_index'])==(bi,attempt,expected_ji),'nonserial ledger order')
        current=attempts[bi*2+attempt-1];jobs=current['jobs'];count=len(jobs)
        require(isinstance(row['run_id'],str),'invalid row run identity')
        if phase=='assigned':
            require(mode=='run' and ji<count and all(row[k] is None for k in ('verdict','receipt_sha256','failure_reason')),'invalid assignment phase')
            a=row['assignment'];closed(a,ASSIGNMENT_KEYS)
            for name,lo,hi in [('block_index',0,len(blocks)-1),('attempt',1,2),('job_index',0,31)]: integer(a[name],lo,hi)
            require((a['block_index'],a['attempt'],a['job_index'])==(bi,attempt,ji),'assignment coordinates differ')
            run=a['run_id'];project=a['project']
            require(isinstance(run,str) and re.fullmatch('br_[0-9a-f]{32}',run) and run==row['run_id'] and run not in assignments,'duplicate/invalid run identity')
            require(isinstance(project,str) and re.fullmatch('arr-run-[0-9a-f]{12}',project) and project not in projects,'duplicate/invalid project')
            require(a['directory']==str(original_root/'runs'/run),'assignment directory outside recorded batch')
            closed(a['limits'],{'run_timeout_ms','cleanup_timeout_ms','artifact_budget_bytes'})
            for value in a['limits'].values(): integer(value,1,1<<40)
            require(a['limits']==dict(run_timeout_ms=schedule['limits']['run_timeout_ms'],cleanup_timeout_ms=schedule['limits']['cleanup_timeout_ms'],
                artifact_budget_bytes=schedule['limits']['per_run_artifact_bytes']),'assignment limits differ')
            validate_resolution(a['resolution'])
            if templates is not None:
                from scripts.prepared_inputs import check_common_template
                check_common_template(a['resolution']['config'],templates[a['resolution']['config']['workload']['profile']])
            if fixture:
                require(a['canonical_job'] is None,'functional fixture canonical identity invented')
                expected=deepcopy(blocks[bi]['functional_runs'][ji]);expected['load_plan']['run_id']=run
                require(a['resolution']==expected,'assignment/fixture resolution mismatch')
            else:
                canonical=a['canonical_job'];validate_document('job-resolution',canonical)
                require(canonical['job']==blocks[bi]['jobs'][ji] and canonical['plan']==schedule['plan'] and
                    canonical['template_config_sha256']==schedule['template_sha256'][canonical['job']['profile']], 'canonical assignment/plan mismatch')
                expected={k:v for k,v in canonical.items() if k not in ('job','plan','template_config_sha256','h2_eligible','unverified_prerequisites')}
                expected['kind']='protocol2_load_resolution'
                require(a['resolution']==expected and expected['load_plan']['run_id']==run,'canonical/load identity mismatch')
            assignments[run]=dict(assignment=a,finished=None,slot=jobs[ji]);projects.add(project)
            jobs[ji].update(state='assigned_no_terminal',run_id=run)
            current['state']='incomplete';pending=a;mode='finish'
        elif phase=='finished':
            require(mode=='finish' and pending and row['run_id']==pending['run_id'] and row['assignment'] is None and row['failure_reason'] is None,'unmatched finished row')
            verdict=row['verdict'];closed(verdict,{'kind','reason'})
            require(verdict['kind'] in ('observed','external_invalid','fatal') and isinstance(verdict['reason'],str) and
                    len(verdict['reason'].encode('utf-8'))<=256 and (verdict['kind']!='external_invalid' or verdict['reason']),'invalid verdict')
            if row['receipt_sha256'] is not None: sha(row['receipt_sha256'])
            require(verdict['kind']=='fatal' or row['receipt_sha256'] is not None,'nonfatal without retained receipt hash')
            jobs[ji].update(state='finished',verdict=verdict,receipt_sha256=row['receipt_sha256'])
            assignments[pending['run_id']]['finished']=row;pending=None;finished+=1
            if verdict['kind']=='fatal': current['state']='fatal';mode='terminal';terminal='fatal';continue
            ji+=1
            if verdict['kind']=='external_invalid': external=True;invalid+=1
            mode=('skip' if external else 'run') if ji<count else 'summary'
        elif phase=='not_attempted':
            require(row['assignment'] is None and row['verdict'] is None and row['receipt_sha256'] is None,'invalid not-attempted payload')
            if mode=='finish':
                require(pending and row['run_id']==pending['run_id'] and row['failure_reason']=='parent_canceled_before_dispatch','invalid pre-dispatch cancellation')
                jobs[ji].update(state='not_attempted',reason=row['failure_reason']);pending=None
                current['state']='aborted';mode='terminal';terminal='before_dispatch'
            else:
                require(mode=='skip' and ji<count and row['run_id']=='' and row['failure_reason']=='block_attempt_invalid','invalid skipped slot')
                jobs[ji].update(state='not_attempted',reason=row['failure_reason']);ji+=1
                if ji==count: mode='summary'
        elif phase=='block_attempt_finished':
            require(mode=='summary' and ji==count and row['run_id']=='' and all(row[k] is None for k in ('assignment','receipt_sha256','failure_reason')),'incomplete block summary')
            require(row['verdict']==dict(kind='external_invalid' if external else 'observed',reason=''),'block verdict differs from jobs')
            current['state']='external_invalid' if external else 'observed'
            if external:
                if attempt==2: mode='terminal';terminal='invalid_limit';continue
                attempt=2
            else:
                observed+=1
                if attempt==1: attempts[bi*2+1]['state']='not_needed'
                bi+=1;attempt=1
            ji=0;external=False;mode='run'
        else: raise ValueError('unknown ledger phase')
    allowance=1 if pending and not receipt['artifact_io_success'] else 0
    require(finished<=receipt['runs_attempted']<=finished+allowance and receipt['blocks_observed']==observed and
            receipt['external_invalid_attempts']==invalid,'receipt/ledger counters differ')
    if receipt['status']=='completed': require(bi==len(blocks) and pending is None,'completed with unfinished blocks')
    if receipt['status']=='invalid_limit': require(terminal=='invalid_limit','invalid-limit without two external attempts')
    if terminal=='invalid_limit': require(receipt['status']=='invalid_limit','lost invalid-limit status')
    if terminal=='before_dispatch': require(receipt['status']=='aborted','dispatch cancellation must remain aborted')
    if terminal=='fatal': require(receipt['status'] in ('invalid','aborted'),'fatal cannot complete')
    report['ledger_counts']=dict(finished=finished,blocks_observed=observed,external_invalid_attempts=invalid)
    return assignments


def verify_batch(root,*,recorded_root=None,canonical_plan=None,source_evidence=None,registration_evidence_root=None,compiler_evidence=None,
                 max_events=MAX_EVENTS,max_files=10000,max_bytes=1<<30):
    integer(max_events,1,10000000);root=Path(root).absolute()
    from scripts.compiler_provenance import validate_compiler_options
    validate_compiler_options(compiler_evidence)
    from scripts.source_options import validate_evidence
    validate_evidence(source_evidence)
    report=dict(schema_version=1,protocol_version=2,kind='batch_attempt_verification',batch_id=None,
        research_results=False,h1_eligible=False,h2_eligible=False,scientific_eligibility_verified=False,
        gates={name:gate('unknown','not_verified') for name in ('integrity','schedule','ledger','run_binding','run_quality','canonical_plan_binding','prepared_inputs','registration_inputs','registration_reference_integrity','compiler_reproduction','compiler_run_source_alignment','plan_provenance','exclusion_evidence')},
        attempts=[],runs={},frozen_plan_sha256=None,frozen_plan_origin=None)
    def check(name,action):
        try:
            value=action();report['gates'][name]=value if isinstance(value,dict) and 'status' in value else gate('pass');return value
        except ERRORS: report['gates'][name]=gate('fail',name+'_invalid');return None
    before=check('integrity',lambda:inventory(root,max_files=max_files,max_bytes=max_bytes,verify_receipts=False))
    if before is None: return report
    report['input_inventory_sha256']=hashlib.sha256(index_bytes(before)).hexdigest()
    hashes={e['path']:e['sha256'] for e in before['files']};reader=BatchReader(root,hashes,max_events)
    def finish():
        after=check('integrity',lambda:inventory(root,max_files=max_files,max_bytes=max_bytes,verify_receipts=False))
        if after is not None and after!=before: report['gates']['integrity']=gate('fail','source_changed_during_batch_verification')
        if report['gates']['registration_reference_integrity']['status']=='pass':
            check('registration_reference_integrity',lambda:registration_guard_for_report(root,report,registration_evidence_root,
                  max_files=max_files,max_bytes=max_bytes))
        if compiler_evidence is not None and report['gates']['compiler_reproduction']['status']=='pass':
            from scripts.compiler_provenance import compiler_guard_for_report
            check('compiler_reproduction',lambda:compiler_guard_for_report(report,compiler_evidence))
            if any(report['gates'][key]['status']=='fail' for key in ('compiler_reproduction','integrity','registration_reference_integrity')):
                report['gates']['compiler_reproduction']=gate('fail','compiler_or_input_changed_at_audit_end')
                report['gates']['plan_provenance']=gate('fail','compiler_reproduction_failed')
                report['gates']['compiler_run_source_alignment']=gate('unknown','compiler_not_verified')
        return report
    receipt=check('ledger',lambda:reader.document('execution-receipt.json'))
    if receipt is None: return finish()
    if check('ledger',lambda:validate_receipt(receipt,reader)) is None and report['gates']['ledger']['status']=='fail': return finish()
    report['batch_id']=receipt['batch_id'];report['receipt_status']=receipt['status']
    monotonic=receipt['kind']=='functional_monotonic_batch_execution'
    parent_reference=None
    if monotonic:
        report['clock_source']=receipt['clock_source']
        def producer_source():
            nonlocal parent_reference
            if 'producer-reference.json' not in hashes:
                return gate('unknown','parent_producer_reference_unavailable')
            require(receipt['artifact_sha256'].get('producer-reference.json')==hashes['producer-reference.json'],
                    'parent SDK reference not bound')
            parent_reference=reader.document('producer-reference.json','producer-monotonic-reference')
            return gate('pass')
        check('producer_source',producer_source)
    report['receipt_sha256']=hashes['execution-receipt.json'];report['schedule_sha256']=hashes.get('batch-schedule.json')
    schedule=check('schedule',lambda:reader.document('batch-schedule.json'))
    if schedule is None: return finish()
    check('schedule',lambda:validate_schedule(schedule))
    if report['gates']['schedule']['status']=='fail': return finish()
    captured=check('prepared_inputs',lambda:audit_prepared_inputs(reader,schedule,receipt,report))
    captured=captured if isinstance(captured,tuple) else None
    def registration_references():
        from scripts.registration_evidence import audit_registration_references
        require(captured is not None or registration_evidence_root is None,'external registration evidence without captured inputs')
        registration=None if captured is None else reader.document('batch-inputs.json')['registration']
        state,observation=audit_registration_references(registration,registration_evidence_root,max_files=max_files,max_bytes=max_bytes)
        report['registration_reference_observation']=observation
        return state
    check('registration_reference_integrity',registration_references)
    check('canonical_plan_binding',lambda:bound_plan(reader,schedule,canonical_plan,report,captured))
    report['gates']['plan_provenance']=gate('unknown','compiler_registration_source_not_attested_by_plan_file')
    assignments={}
    check('ledger',lambda:audit_ledger(reader,schedule,receipt,root,recorded_root,report,assignments,None if captured is None else captured[1]))
    def binding():
        runs_root=root/'runs'
        run_files={}
        for entry in before['files']:
            parts=entry['path'].split('/',2)
            if len(parts)==3 and parts[0]=='runs': run_files.setdefault(parts[1],[]).append(entry)
        for run,item in assignments.items():
            a=item['assignment']
            report['runs'][run]=dict(block_index=a['block_index'],attempt=a['attempt'],job_index=a['job_index'],project=a['project'],
                receipt_sha256=None,retained=(runs_root/run).is_dir(),canonical_job=a['canonical_job'],verification=None)
        require(all(e['path'] in ROOT_FILES or e['path'].startswith('runs/') for e in before['files']),'unexpected batch root file')
        require({path.name for path in root.iterdir()}<=ROOT_FILES|{'runs'},'unexpected batch root directory')
        # File-only retention omits an empty runs/ directory. Missing attempted
        # payloads are still checked against every ledger slot below.
        retained=set()
        if runs_root.exists():
            require(runs_root.is_dir(),'invalid runs directory')
            require(all(path.is_dir() for path in runs_root.iterdir()),'run child is not a directory')
            retained={path.name for path in runs_root.iterdir()}
        for name in retained: secret_name(name)
        report['orphan_directories']=sorted(retained-assignments.keys())
        require(retained<=assignments.keys(),'orphan retained run directory')
        unknown=[];remaining=max_events-reader.events;quality=[];failures=[]
        for run,item in assignments.items():
            a=item['assignment'];finished=item['finished'];slot=item['slot'];directory=runs_root/run
            prefix='runs/'+run+'/'
            files=run_files.get(run,[])
            entry=report['runs'][run]
            try:
                require(sum(e['bytes'] for e in files)<=a['limits']['artifact_budget_bytes'],'per-run artifact budget exceeded')
                if slot['state']=='not_attempted':
                    require(run not in retained,'pre-dispatch slot has execution artifacts');continue
                if not files or prefix+'execution-receipt.json' not in hashes:
                    require(finished is None or finished['verdict']['kind']=='fatal' and finished['receipt_sha256'] is None,'nonfatal missing raw receipt')
                    unknown.append('retained_receipt_unavailable');entry['reason']='retained_receipt_unavailable';quality.append('unknown');continue
                proof=reader.document(prefix+'execution-receipt.json','compose-monotonic-execution' if monotonic else 'compose-execution')
                require(proof['run_id']==run and proof['project']==a['project'],'retained receipt identity mismatch')
                if monotonic:
                    child=reader.document(prefix+'producer-reference.json','producer-monotonic-reference')
                    require(proof['artifact_sha256'].get('producer-reference.json')==hashes.get(prefix+'producer-reference.json'),
                            'child SDK reference not bound')
                    if parent_reference is None:
                        require(finished is None or finished['verdict']['kind']=='fatal','nonfatal child without parent SDK reference')
                        unknown.append('parent_producer_reference_unavailable')
                    else: require(child==parent_reference,'parent/child SDK reference mismatch')
                entry['receipt_sha256']=hashes[prefix+'execution-receipt.json']
                require(reader.document(prefix+'resolution.json')==a['resolution'] and
                        reader.document(prefix+'resolved-config.json')==a['resolution']['config'] and
                        reader.document(prefix+'load-plan.json')==a['resolution']['load_plan'],'assignment/retained resolution mismatch')
                if finished:
                    if finished['receipt_sha256'] is None: unknown.append('retained_receipt_not_verified_by_executor')
                    else: require(finished['receipt_sha256']==entry['receipt_sha256'],'finished receipt hash mismatch')
                    if finished['verdict']['kind']!='fatal':
                        require(proof['cleanup_verified'] and proof['artifact_io_success'],'nonfatal with unsafe cleanup/IO')
                        require(proof['status']!='aborted','canceled run cannot become external exclusion')
                        require(finished['verdict']['kind']!='observed' or proof['status']=='completed','failed run cannot be observed')
            except ERRORS:
                failures.append(run);entry['binding']=gate('fail','retained_run_binding_invalid')
                # Keep auditing the other assigned runs; a bad run never erases them.
            else: entry['binding']=gate('pass')
            if remaining<1:
                entry['reason']='aggregate_event_budget_exhausted';quality.append('fail');continue
            result=verify_run(directory,max_events=remaining,max_files=max_files,max_bytes=max_bytes,source_evidence=source_evidence)
            remaining-=result.get('events_read',0);entry['verification']=result
            states=[value['status'] for value in result['gates'].values()]
            quality.append('fail' if 'fail' in states else 'unknown' if 'unknown' in states else 'pass')
        metadata=sum(e['bytes'] for e in before['files'] if e['path'] in ROOT_FILES)
        require(metadata<=schedule['metadata_reserve_bytes'] and before['total_bytes']<=schedule['limits']['artifact_budget_bytes'],'retained batch exceeds frozen byte budget')
        report['gates']['run_quality']=gate('fail' if 'fail' in quality else 'unknown' if 'unknown' in quality or not quality else 'pass',
            *(['see_all_run_reports'] if any(s!='pass' for s in quality) else []))
        if failures: return gate('fail','retained_run_binding_invalid')
        return gate('unknown',*sorted(set(unknown))) if unknown else gate('pass')
    check('run_binding',binding)
    report['gates']['exclusion_evidence']=gate('unknown','external_verdict_evidence_not_independently_attested' if receipt['external_invalid_attempts'] else 'no_external_exclusions_claimed')
    if compiler_evidence is not None:
        from scripts.compiler_provenance import capture_from_audit,run_source_alignment
        def compiler():
            state,observation=capture_from_audit(root,report,compiler_evidence,registration_evidence_root=registration_evidence_root,
                                               max_files=max_files,max_bytes=max_bytes)
            report['compiler_reproduction_observation']=observation
            report['gates']['compiler_run_source_alignment']=run_source_alignment(report,observation)
            if state['status']=='fail': report['gates']['plan_provenance']=gate('fail','compiler_reproduction_failed')
            elif state['status']=='pass':
                registered=schedule['plan']['kind']=='protocol2_registered_plan'
                # prepared_inputs already checks exact registration metadata;
                # legacy registration_inputs also tracks unresolved pilot validity.
                ready=registered and all(report['gates'][k]['status']=='pass' for k in ('prepared_inputs','registration_reference_integrity'))
                report['gates']['plan_provenance']=gate('pass') if ready else gate('unknown','registered_metadata_or_references_not_verified')
            return state
        check('compiler_reproduction',compiler)
        if report['gates']['compiler_reproduction']['status']=='fail': report['gates']['plan_provenance']=gate('fail','compiler_reproduction_failed')
    return finish()


def plan_bytes_for_report(root,report,canonical_plan=None):
    if report.get('frozen_plan_origin')=='captured':
        with source_file(Path(root)/'batch-inputs.json') as source: raw=source.read(DOCUMENT_BYTES+1)
        require(len(raw)<=DOCUMENT_BYTES and hashlib.sha256(raw).hexdigest()==report['prepared_inputs_sha256'],'captured inputs changed')
        plan_raw=parse_document(raw.decode('utf-8'))['plan_json'].encode('utf-8')
    else:
        require(canonical_plan is not None,'external plan path required')
        with source_file(Path(canonical_plan)) as source: plan_raw=source.read(DOCUMENT_BYTES+1)
    require(len(plan_raw)<=DOCUMENT_BYTES and hashlib.sha256(plan_raw).hexdigest()==report['frozen_plan_sha256'],'frozen plan changed')
    return plan_raw


def registration_guard_for_report(root,report,evidence_root,*,max_files=10000,max_bytes=1<<30):
    if report['gates']['registration_reference_integrity']['status']!='pass': return
    from scripts.registration_evidence import audit_registration_references
    with source_file(Path(root)/'batch-inputs.json') as source: raw=source.read(DOCUMENT_BYTES+1)
    require(len(raw)<=DOCUMENT_BYTES and hashlib.sha256(raw).hexdigest()==report['prepared_inputs_sha256'],'registration capture changed')
    state,observation=audit_registration_references(parse_document(raw.decode('utf-8'))['registration'],evidence_root,
                                                  max_files=max_files,max_bytes=max_bytes)
    require(state['status']=='pass' and observation==report['registration_reference_observation'],'registration evidence changed before publication')


def audit_and_publish_batch(root,destination,**options):
    root,destination=Path(root).absolute(),Path(destination).absolute()
    require(not destination.exists() and root!=destination and root not in destination.parents,'index destination must be fresh and outside raw')
    resolved_root,resolved_destination=root.resolve(),destination.resolve()
    require(resolved_root!=resolved_destination and resolved_root not in resolved_destination.parents,'index destination resolves inside raw')
    from scripts.compiler_provenance import disjoint_destination,compiler_guard_for_report
    disjoint_destination(destination,options.get('compiler_evidence'))
    if options.get('registration_evidence_root') is not None:
        evidence_root=Path(options['registration_evidence_root']).resolve()
        require(not resolved_destination.is_relative_to(evidence_root) and not evidence_root.is_relative_to(resolved_destination),
                'index destination overlaps registration evidence')
    report=verify_batch(root,**options);raw=encoded(report);require(len(raw)<=INDEX_BYTES,'index metadata byte bound exceeded')
    with tempfile.TemporaryDirectory(prefix='.arr-batch-index-',dir=destination.parent) as temporary:
        stage=Path(temporary)/'index';stage.mkdir(mode=0o700)
        payloads=[('batch-index.json',raw)]
        if report['frozen_plan_sha256'] is not None:
            plan_raw=plan_bytes_for_report(root,report,options.get('canonical_plan'))
            payloads.append(('frozen-plan.json',plan_raw))
        checksums=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in payloads).encode()
        require(sum(len(data) for _,data in payloads)+len(checksums)<=INDEX_BYTES,'aggregate index metadata byte bound')
        for name,data in payloads+[('checksums.sha256',checksums)]:
            descriptor=os.open(stage/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'wb') as stream: stream.write(data);stream.flush();os.fsync(stream.fileno())
        verify_index(stage);sync_directory(stage)
        # Source guards belong after all potentially lengthy staging work.
        # Neither a valid staged index nor its checksums attest current sources.
        if 'input_inventory_sha256' in report:
            current=inventory(root,max_files=options.get('max_files',10000),max_bytes=options.get('max_bytes',1<<30),verify_receipts=False)
            require(hashlib.sha256(index_bytes(current)).hexdigest()==report['input_inventory_sha256'],'raw changed before index publication')
        if report['frozen_plan_sha256'] is not None:
            plan_bytes_for_report(root,report,options.get('canonical_plan'))
        registration_guard_for_report(root,report,options.get('registration_evidence_root'),
                                      max_files=options.get('max_files',10000),max_bytes=options.get('max_bytes',1<<30))
        compiler_guard_for_report(report,options.get('compiler_evidence'))
        publish_directory(stage,destination);sync_directory(destination.parent)
    return report


def verify_index(root):
    root=Path(root).absolute();info=root.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400 and not root.is_symlink(),'invalid index directory')
    names={p.name for p in root.iterdir()}
    require({'batch-index.json','checksums.sha256'}<=names<={'batch-index.json','checksums.sha256','frozen-plan.json'},'index member set mismatch')
    with source_file(root/'batch-index.json') as source: raw=source.read(INDEX_BYTES+1)
    require(len(raw)<=INDEX_BYTES,'index metadata bound')
    with source_file(root/'checksums.sha256') as source: checksum=source.read(256)
    report=parse_document(raw.decode('utf-8'));header(report)
    require(report['kind']=='batch_attempt_verification' and all(report[k] is False for k in
        ('research_results','h1_eligible','h2_eligible','scientific_eligibility_verified')),'invalid index kind/science flags')
    require(isinstance(report['attempts'],list) and isinstance(report['runs'],dict) and isinstance(report['gates'],dict),'invalid index payload')
    def gates(values):
        require(isinstance(values,dict) and 1<=len(values)<=64,'invalid stored gates')
        for name,value in values.items():
            require(isinstance(name,str) and 0<len(name)<=64,'invalid stored gate name');closed(value,{'status','reasons'})
            require(value['status'] in ('pass','fail','unknown') and isinstance(value['reasons'],list) and
                    all(isinstance(r,str) and 0<len(r)<=256 for r in value['reasons']),'invalid stored gate value')
    gates(report['gates'])
    require(len(report['attempts'])<=2048 and len(report['runs'])<=22528,'index collection bounds')
    for attempt in report['attempts']:
        closed(attempt,{'block_index','attempt','state','analysis_selected','jobs'})
        integer(attempt['block_index'],0,1023);integer(attempt['attempt'],1,2)
        require(attempt['state'] in ('not_started','not_needed','incomplete','observed','external_invalid','fatal','aborted') and
                attempt['analysis_selected'] is False and isinstance(attempt['jobs'],list) and 1<=len(attempt['jobs'])<=32,'invalid stored attempt')
        for ji,job in enumerate(attempt['jobs']):
            require(isinstance(job,dict) and {'job_index','state','run_id'}<=job.keys()<={'job_index','state','run_id','reason','verdict','receipt_sha256'},'invalid stored job DTO')
            integer(job['job_index'],ji,ji)
            require(job['state'] in ('scheduled_unassigned','assigned_no_terminal','finished','not_attempted') and
                    (job['run_id'] is None or isinstance(job['run_id'],str) and re.fullmatch('br_[0-9a-f]{32}',job['run_id'])),'invalid stored job state')
    for run,entry in report['runs'].items():
        require(re.fullmatch('br_[0-9a-f]{32}',run) and isinstance(entry,dict),'invalid stored run identity')
        require({'block_index','attempt','job_index','project','receipt_sha256','retained','canonical_job','verification'}<=entry.keys()<=
            {'block_index','attempt','job_index','project','receipt_sha256','retained','canonical_job','verification','binding','reason'},'invalid stored run DTO')
        integer(entry['block_index'],0,1023);integer(entry['attempt'],1,2);integer(entry['job_index'],0,31)
        require(isinstance(entry['project'],str) and re.fullmatch('arr-run-[0-9a-f]{12}',entry['project']) and type(entry['retained']) is bool,'invalid stored project/retention')
        if entry['receipt_sha256'] is not None: sha(entry['receipt_sha256'])
        if entry['canonical_job'] is not None: validate_document('job-resolution',entry['canonical_job'])
        if entry['verification'] is not None:
            value=entry['verification'];header(value)
            require(value['kind']=='observed_run_verification' and all(value[k] is False for k in ('research_results','h1_eligible','h2_eligible')),'invalid stored run report')
            gates(value['gates'])
    expected=hashlib.sha256(raw).hexdigest()+'  batch-index.json\n'
    require(len(raw)+len(checksum)<=INDEX_BYTES,'aggregate metadata bound')
    require(('frozen-plan.json' in names)==(report['frozen_plan_sha256'] is not None),'missing/unexpected frozen plan copy')
    if report['frozen_plan_sha256'] is not None:
        sha(report['frozen_plan_sha256'])
        with source_file(root/'frozen-plan.json') as source: plan_raw=source.read(DOCUMENT_BYTES+1)
        require(len(plan_raw)<=DOCUMENT_BYTES and len(raw)+len(plan_raw)+len(checksum)<=INDEX_BYTES and
            hashlib.sha256(plan_raw).hexdigest()==report['frozen_plan_sha256'],'frozen plan copy hash/bound')
        expected+=report['frozen_plan_sha256']+'  frozen-plan.json\n'
    require(checksum==expected.encode(),'index checksum mismatch')
    return dict(schema_version=1,protocol_version=2,scope='storage_integrity_only',batch_id=report['batch_id'],
        scientific_eligibility_verified=False,research_results=False,h1_eligible=False,h2_eligible=False)


def main():
    from scripts.compiler_provenance import add_compiler_arguments,compiler_options
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('audit','verify-index'))
    parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path)
    parser.add_argument('--recorded-root');parser.add_argument('--canonical-plan',type=Path)
    parser.add_argument('--registration-evidence-root',type=Path)
    add_compiler_arguments(parser)
    parser.add_argument('--max-events',type=int,default=MAX_EVENTS);parser.add_argument('--max-files',type=int,default=10000)
    parser.add_argument('--max-bytes',type=int,default=1<<30)
    for name in ('build','binary','runner'): parser.add_argument('--source-'+name+'-root',type=Path)
    parser.add_argument('--source-repo',type=Path,default=Path.cwd());parser.add_argument('--source-go',default='go')
    from scripts.source_options import add_sdk_arguments,attach_sdk
    add_sdk_arguments(parser)
    args=parser.parse_args()
    compiler=compiler_options(args,parser)
    roots=[args.source_build_root,args.source_binary_root,args.source_runner_root]
    if any(p is not None for p in roots) and not all(p is not None for p in roots): parser.error('all three source roots are required together')
    source=None if roots[0] is None else dict(repo=args.source_repo,build_root=roots[0],binary_root=roots[1],runner_root=roots[2],go=args.source_go)
    source=attach_sdk(args,parser,source)
    if args.command=='verify-index':
        require(args.output is None and args.recorded_root is None and args.canonical_plan is None and args.registration_evidence_root is None and roots[0] is None and compiler is None,'storage verification cannot attest audit inputs')
        print(json.dumps(verify_index(args.input),sort_keys=True));return 0
    options=dict(recorded_root=args.recorded_root,canonical_plan=args.canonical_plan,registration_evidence_root=args.registration_evidence_root,
                 compiler_evidence=compiler,max_events=args.max_events,max_files=args.max_files,max_bytes=args.max_bytes)
    if source is not None: options['source_evidence']=source
    result=verify_batch(args.input,**options) if args.output is None else audit_and_publish_batch(args.input,args.output,**options)
    print(json.dumps(result,sort_keys=True,ensure_ascii=False,allow_nan=False))
    return 1 if any(g['status']=='fail' for g in result['gates'].values()) else 0


if __name__=='__main__':
    try: raise SystemExit(main())
    except ERRORS:
        print('batch-verification: IO/contract/budget failure',file=sys.stderr);raise SystemExit(1)
