"""Fresh bounded raw-to-cohort adapter. Conditional diagnostics, never scientific eligibility."""
import hashlib
import math
from pathlib import Path

from analysis.cohorts import summarize_cohort
from analysis.evidence import validate_source_options,guard_run_source
from analysis.transition_inputs import analyze_transitions
from analysis.periodic_inputs import analyze_periodic
from analysis.router_diagnostics import analyze_router_diagnostics
from analysis.event_series import analyze_event_series
from analysis.physical_classes import analyze_physical_classes
from scripts.artifact_retention import inventory,index_bytes
from scripts.validate_contracts import require,validate_document
from scripts.verify_run import verify_run,RunReader,MAX_EVENTS,parse_document

CORE=('integrity','execution','configuration','events','generator','physical','timeline')
NS=1000000000


class _AnalysisReader(RunReader):
    """One immutable, hash-bound snapshot per stream; final inventory still guards raw."""
    def __init__(self,*args):
        super().__init__(*args);self.cache={};self.schemas={}

    def rows(self,name,schema=None):
        if name not in self.cache:
            self.cache[name]=super().rows(name,schema);self.schemas[name]={schema}
        elif schema is not None and schema not in self.schemas[name]:
            for row in self.cache[name]: validate_document(schema,row)
            self.schemas[name].add(schema)
        return self.cache[name]


def _missing_binding_only(reader,run_id):
    # Missing binding cannot hide a contradictory saved producer anchor. The raw
    # stream has already passed verify_generator; consume it fully for its hash.
    if 'producer-anchor.json' not in reader.hashes: return True
    try:
        saved=reader.document('producer-anchor.json','producer-anchor');anchors=[]
        for line in reader.lines('k6.stdout'):
            message=line.strip()
            if message.startswith('{'): message=parse_document(message)['msg']
            if message.startswith('ARR_ANCHOR '): anchors.append(parse_document(message[len('ARR_ANCHOR '):]))
        return saved['run_id']==run_id and anchors==[saved]
    except (OSError,ValueError,KeyError,TypeError,UnicodeError): return False


def _connection_timings(clients,start,end):
    selected=[row for row in clients if start<=row['send_offset_ns']<end and row['outcome']=='success']
    result={}
    for name in ('blocked','connecting','tls_handshaking'):
        values=[row['timings'][name] for row in selected if row['timings'][name] is not None]
        require(all(type(v) in (float,int) and math.isfinite(v) and v>=0 for v in values),'invalid connection timing')
        values.sort();missing=len(selected)-len(values)
        reason='empty_successes' if not selected else 'missing_success_timing' if missing else None
        result[name]=dict(interval_name=name,unit='ms',sample='success_send_cohort',observed=len(values),
            missing=missing,null_reason=reason,**{'p'+str(p)+'_ms':None if reason else
                values[(p*len(values)+99)//100-1] for p in (50,95,99)})
    return result


def _fault_projection(reader,config,run_id,start,end):
    """Project host ACK bounds onto client offsets under ADR0013 assumptions only."""
    events=config['events']
    require(len(events)==2,'noncanonical E05a event count')
    for event,offset,multiplier in zip(events,(60,180),(5,1)):
        require(event['type']=='state' and event['offset_s']==offset and event['replica_ids']==['replica-4'] and
            event['state']==dict(service_multiplier=multiplier,available=True,fail_probability=0),
            'noncanonical E05a event')
    binding=reader.document('producer-binding.json','producer-binding')
    require(binding['producer']['run_id']==run_id and binding['warmup_ns']==start,'foreign binding/warmup')
    timeline=reader.rows('timeline.jsonl','timeline')
    bounds=[]
    for event in events:
        matching=[r for r in timeline if r['phase']=='measurement' and r['event_id']==event['event_id'] and r['target']=='replica-4']
        require(len(matching)==1,'missing/duplicate applied fault')
        row=matching[0]
        require(row['run_id']==run_id and row['attempted'] and row['outcome']=='applied' and
            row['origin_utc']==binding['estimated_measurement_origin_utc'] and row['action']=='state' and
            row['planned_offset_ns']==event['offset_s']*NS and row['state']==event['state'],'fault/binding/config mismatch')
        a,b=row['actual_lower_offset_ns'],row['actual_upper_offset_ns']
        require(type(a) is int and type(b) is int and 0<=a<=b<=9007199254740991,'invalid applied bounds')
        bounds.append((a,b))
    lower=binding['conditional_lower_ns'];upper=binding['conditional_upper_ns']
    require(all(type(v) is int for v in (lower,upper,binding['warmup_ns'])),'integer clock offsets required')
    mid=lower+(upper-lower)//2
    a,b=bounds[0]
    points=dict(nominal=start+(a+b)//2,conditional_left=start+a+mid-upper,conditional_right=start+b+mid-lower)
    next_lower=start+bounds[1][0]+mid-upper
    require(start<=points['conditional_left']<=points['nominal']<=points['conditional_right']<next_lower<=end,
        'projected event outside measurement/phase')
    return dict(projection_scope='conditional_projection_only',absolute_clock_error_bound_ns=None,
        conditional_origin_lower_ns=lower,conditional_origin_upper_ns=upper,
        applied_lower_offset_ns=a,applied_upper_offset_ns=b,event_id=events[0]['event_id'],target='replica-4',
        next_event_conditional_lower_ns=next_lower,**{name+'_t0_ns':point for name,point in points.items()})


def _unavailable(reason):
    return dict(variants=None,timing=None,null_reason=reason)


def analyze_run(root,*,max_events=MAX_EVENTS,max_files=10000,max_bytes=1<<30,source_evidence=None):
    """Read a fresh run only. Returned calculations do not verify job/pair/freeze or accuracy.

    Quality failures are retained with null calculations. IO/budget/hash mutation may
    raise instead; callers must never publish a partially calculated artifact.
    """
    root=Path(root).absolute()
    source_evidence=validate_source_options(source_evidence)
    require(type(max_events) is int and 1<=max_events<=10000000,'invalid aggregate event bound')
    before=inventory(root,max_files=max_files,max_bytes=max_bytes)
    fingerprint=hashlib.sha256(index_bytes(before)).hexdigest()
    report=verify_run(root,max_events=max_events,max_files=max_files,max_bytes=max_bytes,source_evidence=source_evidence)
    require(report.get('input_inventory_sha256')==fingerprint,'raw inventory differs from fresh verification')
    hashes={entry['path']:entry['sha256'] for entry in before['files']}
    gates=report['gates']
    missing_clock='producer-binding.json' not in hashes
    reader=_AnalysisReader(root,hashes,max_events)
    missing_clock_only=missing_clock and all(gates[name]['status']=='pass' for name in CORE) and _missing_binding_only(reader,report['run_id'])
    failures=[name for name,g in gates.items() if g['status']=='fail' and not (name=='clock_binding' and missing_clock_only)]
    blockers=sorted(set(failures)|{name for name in CORE if gates[name]['status']!='pass'})
    if report.get('receipt_kind')!='owned_compose_functional_execution': blockers.append('owned_compose_execution_required')
    result=dict(schema_version=1,protocol_version=2,kind='observed_primary_run_calculation',
        scope='descriptive_functional',research_results=False,h1_eligible=False,h2_eligible=False,h3_eligible=False,
        source_verified=gates['source']['status']=='pass',job_identity_verified=False,pair_identity_verified=False,precision_evidence_verified=False,
        scientific_conclusion=None,scientific_null_reason='protocol_prerequisites_unverified',
        scientific_blockers=sorted({name for name,g in gates.items() if g['status']!='pass'}|
            {'job_identity','pair_identity','frozen_protocol'}),
        status='quality_invalid' if failures else 'quality_unavailable' if blockers else 'descriptive_calculated',
        calculation_blockers=blockers,input_inventory_sha256=fingerprint,verification=report,
        count_basis='fresh_closed_global_generator_A_equals_C_and_client_send_offsets',
        resolution=None,measurement=None,connection_success=None,primary=None,transitions=None,periodic=None,router_diagnostics=None,event_series=None,physical_classes=None)
    if not blockers:
        resolution=reader.document('resolution.json');config=resolution['config']
        start=resolution['measurement_start_offset_ms']*1000000;end=resolution['measurement_end_offset_ms']*1000000
        clients=reader.rows('client-events.jsonl','client-event')
        run_id=report['run_id'];slo=config['observations']['slo_ms']*1000000
        def cohort(left,right,role=None):
            return summarize_cohort(clients,expected_run_id=run_id,start_ns=left,end_ns=right,
                sent_count=sum(left<=row['send_offset_ns']<right for row in clients),slo_ns=slo,
                sensitivity_role=role,max_events=max_events)
        measurement=cohort(start,end)
        require(measurement['counts']['terminal']==report['observations']['measurement_client_cohort']['terminal_count'],
            'fresh audit/cohort disagreement')
        result.update(resolution=resolution,measurement=measurement,connection_success=_connection_timings(clients,start,end),primary={})
        algorithm=(config['algorithm'],config['variant'])
        dae=algorithm==('p2c_dae','default');no_age=algorithm==('p2c_dae','no_age');peak=algorithm==('p2c_peak_ewma','default')
        if config['workload']['profile']=='delay' and slo==100000000:
            if config['scenario']=='E01':
                reason='primary_role_not_applicable' if not (dae or no_age) else 'primary_duration_not_300s' if end-start!=300*NS else (
                    'native_success_timing_incomplete' if measurement['native_http_success']['missing'] else None)
                result['primary']['H2']=_unavailable(reason) if reason else dict(variants=dict(nominal=measurement),timing=None,null_reason=None)
            elif config['scenario']=='E05a':
                timing=None;reason=None
                if missing_clock or gates['clock_binding']['status']!='pass': reason='clock_binding_unavailable'
                else:
                    try: timing=_fault_projection(reader,config,run_id,start,end)
                    except (ValueError,KeyError,TypeError,UnicodeError): reason='fault_projection_invalid'
                for hypothesis,width,applies in [('H1',5*NS,dae or no_age),('H3',60*NS,dae or peak)]:
                    unavailable='primary_role_not_applicable' if not applies else reason
                    if unavailable:
                        result['primary'][hypothesis]=_unavailable(unavailable);continue
                    points={name:timing[name+'_t0_ns'] for name in ('nominal','conditional_left','conditional_right')}
                    if any(point+width>min(end,timing['next_event_conditional_lower_ns']) for point in points.values()):
                        result['primary'][hypothesis]=_unavailable('primary_window_outside_phase');continue
                    variants={}
                    for name,point in points.items():
                        variants[name]=cohort(point,point+width)
                        variants[name+'_quantization']=cohort(point,point+width,'treatment' if dae else 'comparator')
                    result['primary'][hypothesis]=dict(variants=variants,timing=timing,null_reason=None)
        result['transitions']=analyze_transitions(reader,config,clients,run_id,start,end,max_events=max_events)
        result['periodic']=analyze_periodic(reader,config,clients,run_id,start,end,max_events=max_events)
        result['router_diagnostics']=analyze_router_diagnostics(reader,config,clients,run_id,start,end,result['transitions'],max_events=max_events)
        result['event_series']=analyze_event_series(reader,config,clients,run_id,start,end,result['router_diagnostics'],result['transitions'],max_events=max_events)
        result['physical_classes']=analyze_physical_classes(reader,config,clients,run_id,start,end,max_events=max_events)
    guard_run_source(root,report,source_evidence)
    require(inventory(root,max_files=max_files,max_bytes=max_bytes)==before,'raw changed during analysis')
    return result
