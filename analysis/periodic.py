"""Bounded descriptive temporal diagnostics; integer selection, no scientific attestation."""
import math
from fractions import Fraction

from analysis.cohorts import DEFAULT_MAX_EVENTS
from analysis.transitions import _Series,_ns,_peak_overshoot
from scripts.validate_contracts import require

NS=1000000000
BIN=5*NS


def _bounded(values):
    result=[]
    for value in values:
        require(len(result)<128,'periodic bin budget exceeded');result.append(value)
    return result


def _better(candidate,best):
    # Compare signed C/sqrt(D) exactly, including negative maxima and exact ties.
    c,d=candidate;b,e=best
    sign=lambda v:(v>0)-(v<0)
    if sign(c)!=sign(b): return sign(c)>sign(b)
    if c==0: return False
    left,right=c*c*e,b*b*d
    return left>right if c>0 else left<right


def lag_from_bins(target_rates_rps,success_p95_ns):
    rates=_bounded(target_rates_rps);response=_bounded(success_p95_ns)
    require(len(rates)==len(response) and all(type(v) is int and 0<=v<=1000000000 for v in rates) and
        all(v is None or _ns(v) for v in response),'invalid lag vectors/units')
    missing=[i for i,v in enumerate(response) if v is None];curve=[];best=None;selected=None
    for shift in range(7):
        n=max(0,len(rates)-shift);reason='missing_response_bins' if missing else 'insufficient_overlap' if n<2 else None
        moment=None;coefficient=None
        if reason is None:
            x=rates[:n];y=response[shift:]
            c=n*sum(a*b for a,b in zip(x,y))-sum(x)*sum(y)
            vx=n*sum(a*a for a in x)-sum(x)**2;vy=n*sum(b*b for b in y)-sum(y)**2
            if not vx or not vy: reason='constant_overlap'
            else:
                moment=(c,vx*vy);coefficient=max(-1.,min(1.,c/math.sqrt(vx*vy)))
                if best is None or _better(moment,best): best=moment;selected=shift
        curve.append(dict(lag_s=shift*5,n_pairs=n,correlation=coefficient,null_reason=reason))
    return dict(scope='calculation_only',research_results=False,lag_ns=None if selected is None else selected*BIN,
        lag_s=None if selected is None else selected*5,lag_step_s=5,lag_limit_s=30,
        at_search_boundary=selected==6 if selected is not None else None,
        null_reason=('missing_response_bins' if missing else 'no_defined_correlation') if selected is None else None,
        missing_bin_indices=missing,tie_rule='earliest_exact_maximum',curve=curve,
        interpretation='descriptive_correlation_not_causal_delay')


def selection_oscillation(bins):
    bins=_bounded(bins);points=[];values=[]
    for b in bins:
        counts=b['selection_counts'];total=b['reservations']
        require(isinstance(counts,dict) and 1<=len(counts)<=128 and all(isinstance(k,str) and k for k in counts) and
            type(total) is int and total>=0 and all(type(v) is int and v>=0 for v in counts.values()) and
            sum(counts.values())==total,'invalid reservation vector')
    for i,(a,b) in enumerate(zip(bins,bins[1:])):
        require(a['selection_counts'].keys()==b['selection_counts'].keys(),'different replica vectors')
        reason='zero_reservations' if not a['reservations'] or not b['reservations'] else None
        value=None if reason else sum((abs(Fraction(v,a['reservations'])-Fraction(b['selection_counts'][k],b['reservations']))
            for k,v in a['selection_counts'].items()),Fraction())
        if value is not None: values.append(value)
        points.append(dict(left_bin=i,right_bin=i+1,l1=None if value is None else float(value),null_reason=reason))
    reason='insufficient_bins' if not points else 'missing_adjacent_vectors' if len(values)!=len(points) else None
    return dict(mean_l1=None if reason else float(sum(values,Fraction())/len(values)),null_reason=reason,
        pairs=points,aggregation='mean_exact_fraction_all_adjacent_pairs')


def periodic(clients,routers,*,expected_run_id,replica_ids,start_ns,end_ns,target_rates_rps,max_events=DEFAULT_MAX_EVENTS):
    rates=_bounded(target_rates_rps)
    require(_ns(start_ns) and _ns(end_ns) and end_ns>start_ns and (end_ns-start_ns)%(60*NS)==0 and
        12<=len(rates)<=128 and len(rates)*BIN==end_ns-start_ns and
        all(type(v) is int and 0<=v<=1000000000 for v in rates),'invalid periodic grid/target rates')
    require(0<rates[0]<rates[6] and all(v==rates[6*((i//6)%2)] for i,v in enumerate(rates)),
        'periodic targets must alternate low/high 30s plateaus')
    series=_Series(clients,routers,expected_run_id=expected_run_id,replica_ids=replica_ids,max_events=max_events)
    accumulators=[series._acc() for _ in rates];tails=[series._acc() for _ in range(len(rates)//6)]
    for row in series.rows:
        send=row[0]
        if start_ns<=send<end_ns:
            offset=send-start_ns;series._feed(accumulators[offset//BIN],row)
            if offset%(30*NS)>=20*NS: series._feed(tails[offset//(30*NS)],row)
    bins=[series._stats(a,start_ns+i*BIN,start_ns+(i+1)*BIN) for i,a in enumerate(accumulators)]
    response=[b['p95_ns'] if b['success']>=100 else None for b in bins]
    for b,p,rate in zip(bins,response,rates):
        b.update(target_rate_rps=rate,lag_response_p95_ns=p,
            lag_response_null_reason='insufficient_bin_successes' if p is None else None)
    plateaus=[]
    for i,tail in enumerate(tails):
        stats=series._stats(tail,start_ns+(i*30+20)*NS,start_ns+(i*30+30)*NS)
        plateaus.append(dict(index=i,level='low' if i%2==0 else 'high',initial_plateau=i==0,
            reference_basis='descriptive_pooled_last_10s_not_equilibrium',reference=stats,
            peak_overshoot=_peak_overshoot(bins[i*6:(i+1)*6],stats['p95_ns'],
                reference_ok=stats['success']>=100,reference_reason='insufficient_tail_successes')))
    cycles=[dict(index=i,start_ns=start_ns+i*60*NS,end_ns=start_ns+(i+1)*60*NS,
        lag=lag_from_bins(rates[i*12:(i+1)*12],response[i*12:(i+1)*12]),
        selection_oscillation=selection_oscillation(bins[i*12:(i+1)*12])) for i in range(len(rates)//12)]
    return dict(schema_version=1,protocol_version=2,kind='periodic_diagnostic_calculation',scope='calculation_only',
        research_results=False,source_verified=False,time_alignment_verified=False,client_closure_verified=False,
        run_id=expected_run_id,records_checked=series.records,bin_ns=BIN,minimum_successes=100,
        selection_basis='request_id_join_of_client_send_cohort',bins=bins,plateaus=plateaus,cycles=cycles,
        lag=lag_from_bins(rates,response),selection_oscillation=selection_oscillation(bins),
        cycles_are_independent_repetitions=False,
        minimum_data_offset_ns=max(end_ns,*(b['last_terminal_ns'] or 0 for b in bins)))
