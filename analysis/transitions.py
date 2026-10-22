"""Retrospective operational stabilization on client send cohorts; no source attestation."""
from fractions import Fraction

from analysis.cohorts import nearest_rank,DEFAULT_MAX_EVENTS,MAX_EVENTS
from analysis.precision import MAX_SAFE_NS
from scripts.validate_contracts import validate_document,require

WINDOW=10000000000
SLO=100000000


def _ns(value): return type(value) is int and 0<=value<=MAX_SAFE_NS


class _Series:
    def __init__(self,clients,routers,*,expected_run_id,replica_ids,max_events):
        require(isinstance(expected_run_id,str) and expected_run_id.strip() and len(expected_run_id)<=64,'invalid run identity')
        require(type(max_events) is int and 1<=max_events<=MAX_EVENTS,'invalid aggregate record bound')
        require(not isinstance(replica_ids,(str,bytes)),'invalid replica identities')
        ids=[]
        for replica in replica_ids:
            require(len(ids)<128 and isinstance(replica,str) and replica.strip() and len(replica)<=64 and replica not in ids,
                'invalid/bounded replica identities')
            ids.append(replica)
        require(ids,'empty replica identities');self.ids=tuple(ids)
        self.run=expected_run_id;self.max_events=max_events;self.rows=[];self.choices={};requests=set();indices=set();tokens=set();checked=0
        for row in clients:
            checked+=1;require(checked<=max_events,'aggregate record bound exceeded');validate_document('client-event',row)
            require(row['run_id']==expected_run_id and type(row['work_index']) is int and
                all(_ns(row[k]) for k in ('send_offset_ns','terminal_offset_ns','full_call_duration_ns')),'foreign/invalid client units')
            require(row['request_id'] not in requests and row['work_index'] not in indices,'duplicate client identity')
            require(row['replica_id'] is None or row['replica_id'] in self.ids,'foreign client replica')
            requests.add(row['request_id']);indices.add(row['work_index'])
            self.rows.append((row['send_offset_ns'],row['full_call_duration_ns'],row['outcome']=='success',
                row['request_id'],row['terminal_offset_ns'],row['replica_id']))
        for row in routers:
            checked+=1;require(checked<=max_events,'aggregate record bound exceeded');validate_document('router-event',row)
            require(row['run_id']==expected_run_id and row['request_id'] not in self.choices,'foreign/duplicate router identity')
            token=row['token_id'];reserved=token is not None
            require(reserved==(row['selected_reason']!='reject'),'reservation/rejection mismatch')
            if reserved:
                require(type(token) is int and token not in tokens and row['replica_id'] in self.ids and
                    _ns(row['reserve_offset_ns']) and _ns(row['terminal_offset_ns']) and
                    row['reserve_offset_ns']<=row['terminal_offset_ns'],'invalid/duplicate reservation')
                tokens.add(token)
            self.choices[row['request_id']]=(row['replica_id'] if reserved else None,row['outcome'])
        require(requests==self.choices.keys(),'incomplete client/router arithmetic join')
        for _,_,success,request,_,replica in self.rows:
            selected,outcome=self.choices[request]
            require(not success or selected==replica and outcome=='success','successful client/router mismatch')
        self.records=checked

    def _acc(self):
        return dict(sent=0,error=0,slo_violations=0,durations=[],selection_counts={i:0 for i in self.ids},last_terminal_ns=0)

    def _feed(self,acc,row):
        _,duration,success,request,terminal,_=row
        acc['sent']+=1;acc['error']+=int(not success);acc['slo_violations']+=int(not success or duration>SLO)
        if success: acc['durations'].append(duration)
        selected=self.choices[request][0]
        if selected is not None: acc['selection_counts'][selected]+=1
        acc['last_terminal_ns']=max(acc['last_terminal_ns'],terminal)

    def _stats(self,acc,start,end):
        sent=acc['sent'];success=len(acc['durations']);reserved=sum(acc['selection_counts'].values())
        return dict(start_ns=start,end_ns=end,closure='[start,end)',interval_name='full_call_duration_ns',
            sent=sent,success=success,error=acc['error'],slo_violations=acc['slo_violations'],
            p95_ns=nearest_rank(acc['durations'],95,max_values=self.max_events),
            p95_null_reason=None if success else 'empty_successes',error_fraction=acc['error']/sent if sent else None,
            error_null_reason=None if sent else 'zero_sent',goodput_rps=success*1000000000/(end-start),
            reservations=reserved,selection_counts=dict(acc['selection_counts']),
            selection_shares={i:v/reserved for i,v in acc['selection_counts'].items()} if reserved else None,
            shares_null_reason=None if reserved else 'zero_reservations',last_terminal_ns=acc['last_terminal_ns'] if sent else None)

    def grid(self,start,end,width,*,end_aligned=False):
        require(all(_ns(v) for v in (start,end,width)) and width>0 and end>start,'invalid diagnostic grid')
        n=(end-start)//width;require(n<=128,'diagnostic window budget exceeded')
        tail=end_aligned and n>0 and start+n*width<end
        acc=[self._acc() for _ in range(n+int(tail))]
        for row in self.rows:
            send=row[0]
            if start<=send<start+n*width: self._feed(acc[(send-start)//width],row)
            if tail and end-width<=send<end: self._feed(acc[-1],row)
        starts=[start+i*width for i in range(n)]+([end-width] if tail else [])
        return [self._stats(a,s,s+width) for a,s in zip(acc,starts)]

    def calculate(self,*,t0_ns,phase_end_ns,reference_start_ns,reference_end_ns):
        require(all(_ns(v) for v in (t0_ns,phase_end_ns,reference_start_ns,reference_end_ns)) and phase_end_ns>t0_ns and
            reference_end_ns-reference_start_ns in (3*WINDOW,6*WINDOW),'invalid phase/reference offsets')
        bins=(phase_end_ns-t0_ns)//WINDOW;require(bins<=64,'phase window budget exceeded')
        result=dict(schema_version=1,protocol_version=2,kind='operational_stabilization_calculation',scope='calculation_only',
            research_results=False,source_verified=False,time_alignment_verified=False,client_closure_verified=False,
            run_id=self.run,records_checked=self.records,selection_basis='request_id_join_of_client_send_cohort',
            window_ns=WINDOW,minimum_successes=100,t0_ns=t0_ns,phase_end_ns=phase_end_ns,
            reference_window=dict(start_ns=reference_start_ns,end_ns=reference_end_ns),
            candidate_coverage_end_ns=t0_ns+bins*WINDOW,horizon_ns=(bins-3)*WINDOW if bins>=3 else None,
            status='unavailable',null_reason=None,adaptation_time_ns=None,right_censored=False,
            first_verified_start_ns=None,earliest_reporting_offset_ns=None,minimum_data_offset_ns=None,
            reference=None,candidate_bins=[],candidate_triples=[],post_event_bins_5s=[],
            peak_overshoot=dict(value_ns=None,null_reason='reference_unavailable'))
        if bins<3:
            result['null_reason']='insufficient_phase_horizon';return result
        if not (t0_ns<=reference_start_ns<reference_end_ns<=phase_end_ns):
            result['null_reason']='reference_outside_phase';return result
        candidate=[self._acc() for _ in range(bins)]
        refs=[self._acc() for _ in range((reference_end_ns-reference_start_ns)//WINDOW)];pooled=self._acc()
        for row in self.rows:
            send=row[0]
            if t0_ns<=send<t0_ns+bins*WINDOW: self._feed(candidate[(send-t0_ns)//WINDOW],row)
            if reference_start_ns<=send<reference_end_ns:
                self._feed(refs[(send-reference_start_ns)//WINDOW],row);self._feed(pooled,row)
        ref=self._stats(pooled,reference_start_ns,reference_end_ns)
        means=None if any(not sum(a['selection_counts'].values()) for a in refs) else {i:sum(
            (Fraction(a['selection_counts'][i],sum(a['selection_counts'].values())) for a in refs),Fraction())/len(refs) for i in self.ids}
        ref_bins=[];candidate_bins=[]
        for accumulators,start,target in ((refs,reference_start_ns,ref_bins),(candidate,t0_ns,candidate_bins)):
            for index,acc in enumerate(accumulators):
                stats=self._stats(acc,start+index*WINDOW,start+(index+1)*WINDOW)
                target.append(stats|dict(evaluation=_within(stats,ref,means)))
        states=[b['evaluation']['passed'] for b in ref_bins]
        stable=False if False in states else None if None in states else True
        result['reference']=dict(pooled=ref,bins=ref_bins,selection_method='mean_10s_bin_fractions',
            mean_selection_shares=None if means is None else {i:float(v) for i,v in means.items()},
            stable=stable,stability_null_reason='insufficient_reference_observations' if stable is None else None)
        result['candidate_bins']=candidate_bins
        post=self.grid(t0_ns,phase_end_ns,WINDOW//2,end_aligned=True)
        result['post_event_bins_5s']=post
        result['peak_overshoot']=_peak_overshoot(post,ref['p95_ns'],reference_ok=stable is True,
            reference_reason='unstable_reference')
        result['minimum_data_offset_ns']=max(reference_end_ns,phase_end_ns,
            *(a['last_terminal_ns'] for a in candidate+refs),*(b['last_terminal_ns'] or 0 for b in post))
        if stable is not True:
            result['null_reason']='unstable_reference';return result
        triples=[]
        for k in range(bins-2):
            statuses=[b['evaluation']['passed'] for b in candidate_bins[k:k+3]]
            passed=False if False in statuses else None if None in statuses else True
            triples.append(dict(start_ns=t0_ns+k*WINDOW,end_ns=t0_ns+(k+3)*WINDOW,passed=passed,
                status='unknown' if passed is None else 'pass' if passed else 'fail',
                null_reason='insufficient_candidate_observations' if passed is None else None))
        result['candidate_triples']=triples
        first=next((i for i,t in enumerate(triples) if t['passed'] is True),None)
        earlier_unknown=any(t['passed'] is None for t in (triples if first is None else triples[:first]))
        if first is not None:
            result['first_verified_start_ns']=triples[first]['start_ns']
            result['earliest_reporting_offset_ns']=triples[first]['end_ns']
            if earlier_unknown: result['null_reason']='earlier_candidate_unresolved'
            else: result.update(status='observed',adaptation_time_ns=first*WINDOW)
        elif earlier_unknown: result['null_reason']='insufficient_candidate_observations'
        else: result.update(status='right_censored',null_reason='right_censored',right_censored=True)
        return result


def _peak_overshoot(windows,reference_p95_ns,*,reference_ok=True,reference_reason='reference_unavailable'):
    missing=[i for i,b in enumerate(windows) if b['success']<100 or b['p95_ns'] is None]
    peak=max(b['p95_ns'] for b in windows) if windows and not missing else None
    reason=reference_reason if not reference_ok else 'reference_unavailable' if reference_p95_ns is None else (
        'insufficient_phase_horizon' if not windows else 'insufficient_bin_successes' if missing else None)
    return dict(interval_name='full_call_duration_ns',minimum_successes_per_bin=100,peak_p95_ns=peak,
        reference_p95_ns=reference_p95_ns,missing_bin_indices=missing,value_ns=None if reason else peak-reference_p95_ns,
        null_reason=reason)


def _within(sample,reference,mean_shares):
    q=sample['p95_ns'];ref=reference['p95_ns']
    latency=None if sample['success']<100 or reference['success']<100 else 10*abs(q-ref)<=max(ref,10000000)
    n,m=sample['sent'],reference['sent']
    errors=None if not n or not m else 100*abs(sample['error']*m-reference['error']*n)<=n*m
    total=sample['reservations']
    shares=None if not total or mean_shares is None else sum((abs(Fraction(v,total)-mean_shares[i])
        for i,v in sample['selection_counts'].items()),Fraction())<=Fraction(1,10)
    checks=dict(p95=latency,error_fraction=errors,selection_shares=shares)
    passed=False if False in checks.values() else None if None in checks.values() else True
    return dict(passed=passed,checks=checks,failed=[k for k,v in checks.items() if v is False],
        unknown=[k for k,v in checks.items() if v is None])


def stabilization(clients,routers,*,expected_run_id,replica_ids,t0_ns,phase_end_ns,reference_start_ns,reference_end_ns,
                  max_events=DEFAULT_MAX_EVENTS):
    return _Series(clients,routers,expected_run_id=expected_run_id,replica_ids=replica_ids,max_events=max_events).calculate(
        t0_ns=t0_ns,phase_end_ns=phase_end_ns,reference_start_ns=reference_start_ns,reference_end_ns=reference_end_ns)
