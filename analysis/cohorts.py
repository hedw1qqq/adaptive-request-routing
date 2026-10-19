"""Bounded client-cohort arithmetic, without IO or claims about source completeness."""
from collections import Counter

from scripts.validate_contracts import require,validate_document

DEFAULT_MAX_EVENTS=200000
MAX_EVENTS=10000000
QUANTIZATION_NS=1000000


def _integer(value,minimum=0):
    return type(value) is int and value>=minimum


def _rank(ordered,percent):
    return ordered[(percent*len(ordered)+99)//100-1] if ordered else None


def nearest_rank(values,percent,*,max_values=DEFAULT_MAX_EVENTS):
    """Exact integer percentile (1..100); empty sample returns None."""
    require(type(percent) is int and 1<=percent<=100,'invalid percentile')
    require(type(max_values) is int and 1<=max_values<=MAX_EVENTS,'invalid sample limit')
    observed=[]
    for value in values:
        require(len(observed)<max_values and _integer(value),'invalid/bounded duration sample')
        observed.append(value)
    return _rank(sorted(observed),percent)


def _quantiles(values,interval,reason=None):
    ordered=sorted(values)
    null_reason=reason or (None if ordered else 'empty_sample')
    return dict(interval_name=interval,n=len(ordered),null_reason=null_reason,
                **{'p'+str(p)+'_ns':None if null_reason is not None else _rank(ordered,p) for p in (50,95,99)})


def summarize_cohort(events,*,expected_run_id,start_ns,end_ns,sent_count,planned_count=None,
                     slo_ns=100000000,sensitivity_role=None,max_events=DEFAULT_MAX_EVENTS):
    """Select by client send time; include terminals after the window (drain).

    sent_count is supplied by the caller, not independently attested here.
    Matching C=A is an arithmetic check, never a source/completeness proof.
    """
    require(isinstance(expected_run_id,str) and 1<=len(expected_run_id)<=64,'invalid expected run ID')
    require(_integer(start_ns) and _integer(end_ns) and end_ns>start_ns,'invalid cohort window')
    require(_integer(slo_ns,1),'invalid SLO')
    require(type(max_events) is int and 1<=max_events<=MAX_EVENTS,'invalid event limit')
    require(_integer(sent_count) and sent_count<=max_events,'invalid supplied send count')
    require(planned_count is None or _integer(planned_count),'invalid planned count')
    require(sensitivity_role in (None,'treatment','comparator'),'invalid sensitivity role')
    requests=set();indices=set();durations=[];successes=[];native=[];errors=Counter()
    terminal_completions=success_completions=violations=missing_native=observed=0
    for row in events:
        require(observed<max_events,'event limit exceeded');observed+=1
        validate_document('client-event',row)
        require(row['run_id']==expected_run_id,'foreign run ID')
        require(all(_integer(row[key]) for key in ('work_index','send_offset_ns','terminal_offset_ns','duration_ns','full_call_duration_ns')) and
                (row['native_http_duration_ns'] is None or _integer(row['native_http_duration_ns'])),'client integer units required')
        require(row['request_id'] not in requests and row['work_index'] not in indices,'duplicate client identity')
        requests.add(row['request_id']);indices.add(row['work_index'])
        success=row['outcome']=='success'
        if start_ns<=row['terminal_offset_ns']<end_ns:
            terminal_completions+=1;success_completions+=int(success)
        if not start_ns<=row['send_offset_ns']<end_ns: continue
        duration=row['full_call_duration_ns'];durations.append(duration)
        violation=not success or duration>slo_ns
        if success:
            successes.append(duration)
            if row['native_http_duration_ns'] is None: missing_native+=1
            else: native.append(row['native_http_duration_ns'])
            if sensitivity_role is not None and abs(duration-slo_ns)<=QUANTIZATION_NS:
                violation=sensitivity_role=='treatment'
        else: errors[row['outcome']]+=1
        violations+=int(violation)
    require(len(durations)==sent_count,'supplied sends differ from cohort terminal count')
    require(planned_count is None or planned_count>=sent_count,'negative implied drops')
    count=len(successes);failed=sent_count-count;width=end_ns-start_ns
    native_reason='empty_successes' if not successes else 'missing_success_native_timing' if missing_native else None
    native_quantiles=_quantiles(native,'native_http_duration_ns',native_reason)
    native_quantiles.update(observed=len(native),missing=missing_native)
    return dict(schema_version=1,protocol_version=2,kind='client_cohort_calculation',research_results=False,
        scope='calculation_only',run_id=expected_run_id,window=dict(start_ns=start_ns,end_ns=end_ns,closure='[start,end)'),
        slo_ns=slo_ns,sensitivity_role=sensitivity_role,sensitivity_ns=QUANTIZATION_NS if sensitivity_role is not None else None,
        supplied_send_count_verified=False,events_checked=observed,
        counts=dict(sent=sent_count,terminal=len(durations),success=count,error=failed,slo_violations=violations,
                    planned=planned_count,dropped=None if planned_count is None else planned_count-sent_count),
        error_counts=dict(sorted(errors.items())),actual_send_rate_rps=sent_count*1000000000/width,
        cohort_goodput_rps=count*1000000000/width,completion_throughput_rps=terminal_completions*1000000000/width,
        completion_success_throughput_rps=success_completions*1000000000/width,
        error_fraction=failed/sent_count if sent_count else None,
        slo_violation_fraction=violations/sent_count if sent_count else None,
        fraction_null_reason=None if sent_count else 'zero_sent',
        planned_demand_failure_fraction=(planned_count-(sent_count-violations))/planned_count if planned_count else None,
        planned_null_reason='not_supplied' if planned_count is None else 'zero_planned' if planned_count==0 else None,
        full_call_success=_quantiles(successes,'full_call_duration_ns'),
        full_call_terminal=_quantiles(durations,'full_call_duration_ns'),native_http_success=native_quantiles)
