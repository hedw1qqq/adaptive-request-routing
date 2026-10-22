"""Conditional age/health diagnostics. Recorder offsets are never client offsets."""
import math

from analysis.cohorts import DEFAULT_MAX_EVENTS
from analysis.transitions import _Series,_ns
from analysis.transition_inputs import _project
from scripts.validate_contracts import require,validate_document

Q=1000000


class DiagnosticBudgetError(ValueError):
    pass


def _budget(count,limit):
    if count>limit: raise DiagnosticBudgetError('aggregate diagnostic record bound')


def _clock(clients,index):
    bounds=[]
    for c in clients:
        if c['outcome']=='success':
            reserve=index[c['request_id']]['reserve_offset_ns']
            bounds.append((c['send_offset_ns']-reserve-Q,c['terminal_offset_ns']-reserve+Q))
    lower=max(a for a,b in bounds) if bounds else None;upper=min(b for a,b in bounds) if bounds else None
    reason='no_successful_request_brackets' if not bounds else 'constant_offset_intersection_empty' if lower>upper else None
    return dict(status='unavailable' if reason else 'conditional',null_reason=reason,successful_brackets=len(bounds),
        client_minus_router_lower_ns=None if reason else lower,client_minus_router_upper_ns=None if reason else upper,
        width_ns=None if reason else upper-lower,quantization_sensitivity_ns=Q,absolute_error_bound_ns=None,
        absolute_error_null_reason='independent_clock_accuracy_unverified',
        time_alignment_verified=False,model='constant_offset_no_steps_unit_rate_assumed')


def _first(rows,window,*,health=False):
    lower,upper,end_lower,end_upper=window
    require(lower<=upper<end_lower<=end_upper,'invalid/overlapping diagnostic phase intervals')
    possible=sorted((r for r in rows if lower<=r['at_ns']<end_upper),key=lambda r:(r['at_ns'],str(r['identity'])))
    certain=[r for r in possible if upper<=r['at_ns']<end_lower]
    first=certain[0] if certain else None
    ambiguous=bool(possible) and (first is None or any(r['at_ns']<first['at_ns'] for r in possible))
    status='boundary_ambiguous' if ambiguous else 'observed' if first is not None else 'not_observed' if health else 'right_censored'
    return dict(status=status,delay_ns=None,delay_null_reason='conditional_interval_only' if status=='observed' else
        'uncertain_phase_boundary' if ambiguous else 'no_recorded_transition_in_phase' if health else 'right_censored',
        delay_interval_ns=None if first is None or ambiguous else
        dict(lower=first['at_ns']-upper,upper=first['at_ns']-lower),
        first_router_offset_ns=None if first is None or ambiguous else first['at_ns'],
        first_identity=None if first is None or ambiguous else first['identity'],
        first_certain_router_offset_ns=None if first is None else first['at_ns'],
        possible_count=len(possible),certain_count=len(certain),
        horizon_interval_ns=dict(lower=end_lower-upper,upper=end_upper-lower),
        right_censored=status=='right_censored',null_reason=None if status=='observed' else
        'uncertain_phase_boundary' if ambiguous else 'no_recorded_transition_in_phase' if health else 'right_censored',
        interpretation='first_recorded_transition' if health else 'conditional_on_complete_router_receipts')


def _trace_summary(traces,index,config,ids,max_records,checked):
    seen=set();changed=0
    for row in traces:
        checked+=1;_budget(checked,max_records);validate_document('policy-trace',row)
        request=row['request_id'];require(request in index and request not in seen,'foreign/duplicate trace request');seen.add(request)
        r=index[request];candidates=row['candidates'];candidate_ids={c['replica_id'] for c in candidates}
        require(row['run_id']==r['run_id'] and row['observation_seed']==config['observations']['seed'] and
            len(candidate_ids)==2 and candidate_ids<=ids and row['winner'] in candidate_ids and row['hypothetical_winner'] in candidate_ids and
            row['selected_reason']==r['selected_reason']=='policy' and row['winner']==r['replica_id'],'invalid trace projection')
        winner=next(c for c in candidates if c['replica_id']==row['winner'])
        require(winner['n_before']==r['n_before'] and winner['score_seconds']==r['score_seconds'] and
            (row['winner']!=row['hypothetical_winner'])==r['age_changes_winner'],'trace/router age mismatch')
        for c in candidates:
            require(_ns(c['oldest_age_ns']) and type(c['n_before']) is int and all(v is None or
                type(v) in (int,float) and math.isfinite(v) and v>=0 for k,v in c.items() if k.endswith('_seconds')),
                'invalid trace units/scores')
        changed+=int(row['winner']!=row['hypothetical_winner'])
    return dict(records=len(seen),age_changed_records=changed,sampling_fraction=config['observations']['pair_trace_fraction'],
        first_decision_source=False,pair_denominator=None,pair_denominator_null_reason='all_pair_count_not_recorded'),checked


def _health(rows,run,ids,max_records,checked):
    groups={i:[] for i in ids}
    for row in rows:
        checked+=1;_budget(checked,max_records);validate_document('health-event',row)
        require(row['run_id']==run and row['replica_id'] in groups and _ns(row['offset_ns']) and type(row['epoch']) is int,
            'foreign/invalid health identity/units')
        groups[row['replica_id']].append(dict(row))
    result={}
    for replica,events in sorted(groups.items()):
        events.sort(key=lambda r:r['epoch']);previous=-1;down=None;cycles=[]
        for index,row in enumerate(events):
            require(row['epoch']==index+1 and row['available']==bool(index%2) and row['offset_ns']>=previous,
                'health epoch/state/order gap')
            previous=row['offset_ns']
            if not row['available']: down=row
            else: cycles.append(dict(down_epoch=down['epoch'],up_epoch=row['epoch'],down_offset_ns=down['offset_ns'],
                up_offset_ns=row['offset_ns'],recorded_down_up_duration_ns=row['offset_ns']-down['offset_ns']))
        result[replica]=dict(transitions=events,recorded_down_up_intervals=cycles,transition_absence_proves_no_transition=False)
    return result,checked


def router_diagnostics(clients,routers,health,traces,*,expected_run_id,config,start_ns,end_ns,boundaries=(),
                       max_events=DEFAULT_MAX_EVENTS):
    require(_ns(start_ns) and _ns(end_ns) and start_ns<end_ns,'invalid diagnostic measurement bounds')
    # Bounded materialization is needed for time-order processing and independent joins.
    raw=[]
    for r in routers:
        require(len(raw)<max_events,'router diagnostic record bound');raw.append(r)
    series=_Series(clients,raw,expected_run_id=expected_run_id,
        replica_ids=[e['id'] for e in config['replicas']['endpoints']],max_events=max_events)
    # _Series has consumed clients exactly once; reconstruct only the fields needed by the clock/cohort.
    clients=[dict(send_offset_ns=s,terminal_offset_ns=e,outcome='success' if ok else 'error',request_id=request)
        for s,d,ok,request,e,replica in series.rows]
    index={r['request_id']:r for r in raw};dae=config['algorithm']=='p2c_dae';changed=[]
    for r in raw:
        require(not (r['age_active'] or r['age_changes_winner']) or dae and config['variant']!='single' and
            r['selected_reason']=='policy' and r['token_id'] is not None,'age flag outside DAE pair policy')
        require(not r['age_changes_winner'] or r['age_active'],'age changed without active term')
        if r['age_changes_winner']: changed.append(dict(at_ns=r['reserve_offset_ns'],identity=r['request_id']))
    groups,checked=_health(health,expected_run_id,set(series.ids),max_events,series.records)
    sampled,checked=_trace_summary(traces,index,config,set(series.ids),max_events,checked)
    cohort={c['request_id'] for c in clients if start_ns<=c['send_offset_ns']<end_ns};selected=[index[r] for r in cohort]
    counts=dict(client_attempts=len(selected),reservations=sum(r['token_id'] is not None for r in selected),
        age_active=sum(r['age_active'] for r in selected),age_changes_winner=sum(r['age_changes_winner'] for r in selected))
    clock=_clock(clients,index);events=[];specs=[dict(event_id='measurement_start',targets=[],kind='client_measurement_boundary',
        start_lower_ns=start_ns,start_upper_ns=start_ns,end_lower_ns=end_ns,end_upper_ns=end_ns)]
    for spec in boundaries:
        require(len(specs)<=64,'diagnostic boundary budget');specs.append(spec)
    for spec in specs:
        spec=dict(spec,targets=list(spec['targets']))
        require(all(_ns(spec[k]) for k in ('start_lower_ns','start_upper_ns','end_lower_ns','end_upper_ns')) and
            spec['start_lower_ns']<=spec['start_upper_ns']<spec['end_lower_ns']<=spec['end_upper_ns'] and
            isinstance(spec['event_id'],str) and 0<len(spec['event_id'])<=128 and isinstance(spec['kind'],str) and
            len(set(spec['targets']))==len(spec['targets']) and set(spec['targets'])<=set(series.ids),'invalid diagnostic boundary')
        event=dict(event_id=spec['event_id'],kind=spec['kind'],client_boundary=spec,router_window=None,age=None,health={})
        if clock['status']!='conditional':
            event['null_reason']='router_client_alignment_unavailable';events.append(event);continue
        low,high=clock['client_minus_router_lower_ns'],clock['client_minus_router_upper_ns']
        window=(spec['start_lower_ns']-high,spec['start_upper_ns']-low,spec['end_lower_ns']-high,spec['end_upper_ns']-low)
        event['router_window']=dict(zip(('start_lower_ns','start_upper_ns','end_lower_ns','end_upper_ns'),window))
        if not window[1]<window[2]:
            event['null_reason']='projected_phase_intervals_overlap';events.append(event);continue
        event['null_reason']=None
        event['age']=_first(changed,window) if dae and config['variant']!='single' else dict(status='not_applicable',null_reason='no_DAE_pair_counterfactual')
        for replica in spec['targets']:
            for available,name in ((False,'down'),(True,'up')):
                rows=[dict(at_ns=r['offset_ns'],identity=r['epoch']) for r in groups[replica]['transitions'] if r['available']==available]
                event['health'].setdefault(replica,{})[name]=_first(rows,window,health=True)
        events.append(event)
    return dict(schema_version=1,protocol_version=2,kind='router_age_health_calculation',scope='calculation_only',
        research_results=False,source_verified=False,time_alignment_verified=False,client_closure_verified=False,
        run_id=expected_run_id,records_checked=checked,clock_translation=clock,measurement_age_counts=counts,
        counts_basis='client_send_cohort_joined_router_receipts',all_run_first_age_change_router_offset_ns=
        min(r['at_ns'] for r in changed) if changed else None,all_run_first_age_change_null_reason=None if changed else
        'no_recorded_age_change' if dae and config['variant']!='single' else 'not_applicable_for_policy',
        sampled_traces=sampled,health=groups,events=events)


def analyze_router_diagnostics(reader,config,clients,run_id,start,end,transitions,*,max_events):
    # Read/hash/budget errors must propagate; semantic diagnostics errors stay visible separately.
    routers=reader.rows('router.stdout','router-event');health=reader.rows('health-events.jsonl','health-event')
    traces=reader.rows('policy-traces.jsonl','policy-trace');boundaries=[];projection_reason=None
    _budget(len(clients)+len(routers)+len(health)+len(traces),max_events)
    if config['events']:
        if 'producer-binding.json' not in reader.hashes: projection_reason='clock_binding_unavailable'
        else:
            binding=reader.document('producer-binding.json','producer-binding');timeline=reader.rows('timeline.jsonl','timeline')
            try:
                points=_project(config,binding,timeline,run_id,start,end)
                for i,event in enumerate(config['events']):
                    p=points[i]['points'];last=points[i+1]['points'] if i+1<len(points) else dict(conditional_left=end,conditional_right=end)
                    boundaries.append(dict(event_id=event['event_id'],targets=event['replica_ids'],kind='conditional_applied_control_'+event['type'],
                        start_lower_ns=p['conditional_left'],start_upper_ns=p['conditional_right'],
                        end_lower_ns=last['conditional_left'],end_upper_ns=last['conditional_right']))
            except (ValueError,KeyError,TypeError): projection_reason='applied_control_projection_invalid';boundaries=[]
    elif config['scenario']=='E03' and transitions and transitions['status']=='calculated':
        calc=transitions['events'][0]['variants']['nominal']
        boundaries.append(dict(event_id='load-restoration-90',targets=[],kind='client_scheduled_load_boundary',
            start_lower_ns=calc['t0_ns'],start_upper_ns=calc['t0_ns'],end_lower_ns=end,end_upper_ns=end))
    try:
        result=router_diagnostics(clients,routers,health,traces,expected_run_id=run_id,config=config,start_ns=start,end_ns=end,
            boundaries=boundaries,max_events=max_events)
    except DiagnosticBudgetError: raise
    except ValueError as error:
        return dict(status='invalid_diagnostics',null_reason=str(error),calculation=None,research_results=False)
    _up_stabilization(result,transitions)
    return dict(status='calculated',null_reason=None,applied_projection_null_reason=projection_reason,calculation=result,research_results=False)


def _up_stabilization(result,transitions):
    by_id={e['event_id']:e for e in (transitions or {}).get('events',[])};clock=result['clock_translation']
    for event in result['events']:
        source=by_id.get(event['event_id'])
        for state in event['health'].values():
            up=state['up'];estimates={}
            if source is not None and up['status']=='observed' and clock['status']=='conditional':
                at=up['first_router_offset_ns'];left=at+clock['client_minus_router_lower_ns'];right=at+clock['client_minus_router_upper_ns']
                for name,calc in source['variants'].items():
                    value=calc.get('first_verified_start_ns') if calc['status']=='observed' else None
                    bounds=None if value is None else dict(lower=value-right,upper=value-left)
                    reason='stabilization_unavailable' if bounds is None else 'stabilization_before_recorded_up' if bounds['upper']<0 else (
                        'up_stabilization_order_ambiguous' if bounds['lower']<0 else None)
                    estimates[name]=dict(delay_ns=None,delay_null_reason=reason or 'conditional_interval_only',conditional_interval_ns=bounds,null_reason=reason,
                        status='unavailable' if reason else 'conditional_interval')
            state['up_to_stabilization']=dict(variants=estimates or None,null_reason=None if estimates else 'recorded_up_or_stabilization_unavailable')
