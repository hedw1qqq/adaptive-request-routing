"""Fresh bounded event-derived plot inputs; no inferred queue or clock accuracy."""
from collections import Counter
from fractions import Fraction

from analysis.cohorts import nearest_rank,DEFAULT_MAX_EVENTS
from analysis.transitions import _Series,_ns
from analysis.router_diagnostics import _trace_summary
from scripts.validate_contracts import require

NS=1000000000
BIN=5*NS
DISTINCT=4096


def _segments(load):
    rate=load['start_rate_rps'];require(type(rate) is int and 1<=rate<=1000000000,'invalid initial target rate')
    rows=[];offset=0
    for i,stage in enumerate(load['stages']):
        require(i<1024,'target stage bound');duration=stage['duration_ms'];target=stage['target_rate_rps']
        require(type(duration) is int and duration>=0 and type(target) is int and 1<=target<=1000000000,'invalid target stage')
        end=offset+duration*1000000;require(_ns(end),'target duration bound')
        if duration: rows.append((offset,end,rate,target))
        offset=end;rate=target
    return rows,offset


def target_integral(load,start,end):
    require(_ns(start) and _ns(end) and start<end,'invalid target integral window')
    stages,total=_segments(load);require(end<=total,'target window outside load')
    area=Fraction()
    for left,right,initial,target in stages:
        a=max(start,left);b=min(end,right)
        if a<b:
            x,y=a-left,b-left
            area+=Fraction(initial*(y-x),NS)+Fraction((target-initial)*(y*y-x*x),2*(right-left)*NS)
    return dict(numerator=area.numerator,denominator=area.denominator,mean_rate_rps=float(area*NS/(end-start)),
        interpretation='continuous_target_integral_not_discrete_planned_iterations')


def _distribution(): return dict(sent=0,error=0,success=0,slo_violations=0,errors=Counter(),values=Counter(),overflow=False)


def _add_distribution(acc,row):
    acc['sent']+=1;success=row['outcome']=='success';acc['success']+=int(success);acc['error']+=int(not success)
    acc['slo_violations']+=int(not success or row['full_call_duration_ns']>100000000)
    if not success: acc['errors'][row['outcome']]+=1;return
    value=row['full_call_duration_ns']
    if not acc['overflow']:
        if value not in acc['values'] and len(acc['values'])>=DISTINCT:
            acc['overflow']=True;acc['values'].clear()
        else: acc['values'][value]+=1


def _finish_distribution(name,acc):
    reason='distinct_duration_budget_exceeded' if acc['overflow'] else 'empty_successes' if not acc['success'] else None
    return dict(work_class=name,interval_name='full_call_duration_ns',sent=acc['sent'],success=acc['success'],error=acc['error'],
        slo_violations=acc['slo_violations'],error_counts=dict(sorted(acc['errors'].items())),
        error_fraction=acc['error']/acc['sent'] if acc['sent'] else None,error_null_reason=None if acc['sent'] else 'zero_sent',
        histogram=None if reason else [[v,n] for v,n in sorted(acc['values'].items())],null_reason=reason,distinct_value_limit=DISTINCT)


def event_series(clients,routers,traces,*,expected_run_id,config,load,start_ns,end_ns,max_events=DEFAULT_MAX_EVENTS,
                 diagnostics=None,transitions=None):
    require(config['observations']['slo_ms']==100 and _ns(start_ns) and _ns(end_ns) and start_ns<end_ns,'noncanonical SLO/window')
    # Keep full rows for work_class and one identity-checked snapshot for temporal joins.
    client_rows=[];router_rows=[]
    for row in clients:
        require(len(client_rows)<max_events,'client plot record bound');client_rows.append(row)
    for row in routers:
        require(len(client_rows)+len(router_rows)<max_events,'aggregate plot record bound');router_rows.append(row)
    series=_Series(client_rows,router_rows,expected_run_id=expected_run_id,
        replica_ids=[e['id'] for e in config['replicas']['endpoints']],max_events=max_events)
    index={r['request_id']:r for r in router_rows};client_index={r['request_id']:r for r in client_rows};trace_rows=[]
    for row in traces:
        require(series.records+len(trace_rows)<max_events,'aggregate plot record bound');trace_rows.append(row)
    _trace_summary(trace_rows,index,config,set(series.ids),max_events,series.records)
    n=(end_ns-start_ns+BIN-1)//BIN;require(n<=128,'plot time-bin bound')
    accumulators=[series._acc() for _ in range(n)];completions=[[0,0] for _ in range(n)]
    replicas=[[dict(selected_count=0,selected_n_sum=0,selected_n_missing=0,age_active_count=0,age_changes_winner_count=0,
        candidate_count=0,candidate_n_sum=0,candidate_age_sum=0)
        for _ in series.ids] for _ in range(n)];positions={replica:i for i,replica in enumerate(series.ids)}
    distributions={name:_distribution() for name in ('all','short','long')}
    for row,original in zip(series.rows,client_rows):
        send,duration,success,request,terminal,replica=row
        if start_ns<=terminal<end_ns:
            at=(terminal-start_ns)//BIN;completions[at][0]+=1;completions[at][1]+=int(success)
        if not start_ns<=send<end_ns: continue
        at=(send-start_ns)//BIN;series._feed(accumulators[at],row)
        _add_distribution(distributions['all'],original);_add_distribution(distributions[original['work_class']],original)
        r=index[request]
        if r['token_id'] is not None:
            a=replicas[at][positions[r['replica_id']]];a['selected_count']+=1;value=r['n_before']
            a['age_active_count']+=int(r['age_active']);a['age_changes_winner_count']+=int(r['age_changes_winner'])
            require(value is None or type(value) is int and value>=0,'invalid selected n_before')
            if value is None: a['selected_n_missing']+=1
            else: a['selected_n_sum']+=value
    for trace in trace_rows:
        send=client_index[trace['request_id']]['send_offset_ns']
        if not start_ns<=send<end_ns: continue
        at=(send-start_ns)//BIN
        for candidate in trace['candidates']:
            a=replicas[at][positions[candidate['replica_id']]];a['candidate_count']+=1
            a['candidate_n_sum']+=candidate['n_before'];a['candidate_age_sum']+=candidate['oldest_age_ns']
    bins=[];replica_bins=[]
    for i,acc in enumerate(accumulators):
        left=start_ns+i*BIN;right=min(end_ns,left+BIN);stats=series._stats(acc,left,right);width=right-left
        stats.update(p50_ns=nearest_rank(acc['durations'],50,max_values=max_events),p99_ns=nearest_rank(acc['durations'],99,max_values=max_events),
            p99_null_reason=None if stats['success'] else 'empty_successes',actual_send_rate_rps=stats['sent']*NS/width,
            completion_throughput_rps=completions[i][0]*NS/width,completion_success_throughput_rps=completions[i][1]*NS/width,
            slo_violation_fraction=stats['slo_violations']/stats['sent'] if stats['sent'] else None,
            fraction_null_reason=None if stats['sent'] else 'zero_sent',target=target_integral(load,left,right),partial_bin=width!=BIN)
        bins.append(stats)
        for replica,a in zip(series.ids,replicas[i]):
            selected=a['selected_count'];sampled=a['candidate_count'];reason='missing_selected_n_before' if a['selected_n_missing'] else 'no_selected_reservations' if not selected else None
            replica_bins.append(dict(start_ns=left,end_ns=right,replica_id=replica,selected_count=selected,total_reservations=stats['reservations'],
                age_active_count=a['age_active_count'],age_changes_winner_count=a['age_changes_winner_count'],
                selection_share=None if not stats['reservations'] else selected/stats['reservations'],shares_null_reason=stats['shares_null_reason'],
                selected_n_before_mean=None if reason else a['selected_n_sum']/selected,selected_n_before_null_reason=reason,
                selected_n_before_missing=a['selected_n_missing'],candidate_snapshots=sampled,
                candidate_inflight_mean=None if not sampled else a['candidate_n_sum']/sampled,
                candidate_oldest_age_mean_ns=None if not sampled else a['candidate_age_sum']/sampled,
                candidate_null_reason=None if sampled else 'no_sampled_candidate_snapshots',
                sampling_basis='candidate_decisions_bucketed_by_client_send_not_uniform_time'))
    boundaries=[];age_markers=[];supplemental=[];diagnostic=(diagnostics or {}).get('calculation')
    if diagnostic:
        clock=diagnostic['clock_translation']
        for e in diagnostic['events']:
            if e['kind']!='client_measurement_boundary': boundaries.append(dict(e['client_boundary']))
            age=e.get('age')
            if age and age['status']=='observed' and clock['status']=='conditional':
                at=age['first_router_offset_ns'];age_markers.append(dict(event_id=e['event_id'],
                    lower_ns=at+clock['client_minus_router_lower_ns'],upper_ns=at+clock['client_minus_router_upper_ns'],
                    interpretation='same_pair_disagreement_not_alternative_trajectory',absolute_accuracy_verified=False))
    for event in (transitions or {}).get('events',[]):
        c=event['variants'].get('nominal')
        if c is None or 't0_ns' not in c: continue
        for a,b in ((0,1),(1,5),(5,60)):
            left=c['t0_ns']+a*NS;right=c['t0_ns']+b*NS
            if left<start_ns or right>min(end_ns,c['phase_end_ns']):
                supplemental.append(dict(event_id=event['event_id'],from_t0_s=a,to_t0_s=b,status='unavailable',null_reason='window_outside_phase',statistics=None));continue
            acc=series._acc()
            for row in series.rows:
                if left<=row[0]<right: series._feed(acc,row)
            supplemental.append(dict(event_id=event['event_id'],from_t0_s=a,to_t0_s=b,status='calculated',null_reason=None,
                statistics=series._stats(acc,left,right),timing_basis='existing_nominal_conditional_t0'))
    return dict(schema_version=1,protocol_version=2,kind='raw_visualization_calculation',scope='descriptive_functional',
        research_results=False,source_verified=False,time_alignment_verified=False,run_id=expected_run_id,status='calculated',
        start_ns=start_ns,end_ns=end_ns,bin_ns=BIN,records_checked=series.records+len(trace_rows),bins=bins,replicas=replica_bins,
        distributions=[_finish_distribution(k,v) for k,v in distributions.items()],boundaries=boundaries,first_age_markers=age_markers,
        applied_projection_null_reason=(diagnostics or {}).get('applied_projection_null_reason','diagnostic_boundaries_unavailable'),
        supplemental_windows=supplemental)


def analyze_event_series(reader,config,clients,run_id,start,end,diagnostics,transitions,*,max_events):
    if config['observations']['slo_ms']!=100:
        return dict(status='unavailable',null_reason='noncanonical_SLO',research_results=False)
    return event_series(clients,reader.rows('router.stdout','router-event'),reader.rows('policy-traces.jsonl','policy-trace'),
        expected_run_id=run_id,config=config,load=reader.document('load-plan.json','load-plan'),start_ns=start,end_ns=end,
        max_events=max_events,diagnostics=diagnostics,transitions=transitions)
