"""Class attribution of complete replica spans; no cross-clock utilization estimate."""
from fractions import Fraction

from analysis.cohorts import DEFAULT_MAX_EVENTS,MAX_EVENTS,summarize_cohort,_quantiles
from analysis.transitions import _ns
from scripts.verify_run import reconcile_events
from scripts.validate_contracts import require,validate_document


def class_diagnostics(clients,routers,physical,*,config,run_id,start_ns,end_ns,max_events=DEFAULT_MAX_EVENTS):
    require(type(max_events) is int and 1<=max_events<=MAX_EVENTS,'invalid physical record bound')
    require(_ns(start_ns) and _ns(end_ns) and start_ns<end_ns,'invalid physical cohort window')
    validate_document('config',config)
    ids=[r['id'] for r in config['replicas']['endpoints']]
    require(set(physical)==set(ids),'physical replica set differs')
    checked=0
    def materialize(stream):
        nonlocal checked
        values=[]
        for row in stream:
            checked+=1;require(checked<=max_events,'aggregate physical record bound');values.append(row)
        return values
    clients=materialize(clients);routers=materialize(routers);physical={i:materialize(physical[i]) for i in ids}
    audit=reconcile_events(clients,routers,physical,run_id=run_id)
    complete=audit['physical']['status']==audit['reconciliation']['status']=='pass'
    invalid=any(audit[k]['status']=='fail' for k in ('physical','reconciliation'))
    status='calculated' if complete else 'invalid' if invalid else 'unavailable'
    physical_reason=None if complete else 'physical_or_reconciliation_failure' if invalid else 'physical_completeness_or_reconciliation_unverified'
    terminals={}
    for replica,records in physical.items():
        for row in records:
            fields=('offset_ns',) if row.get('kind')=='replica_lifecycle' else (
                'admit_offset_ns','start_offset_ns','end_offset_ns','queue_duration_ns','service_duration_ns')
            require(all(row[k] is None or _ns(row[k]) for k in fields),'invalid physical integer units')
            if row.get('kind')!='replica_lifecycle': terminals[row['request_id']]=row
    index={r['request_id']:r for r in routers};selected=[c for c in clients if start_ns<=c['send_offset_ns']<end_ns]
    slo=config['observations']['slo_ms']*1000000
    nominal=config['workload']['profile']=='delay';w=config['workload']
    exposure={name:Fraction(str(w[name+'_ms']))>Fraction(str(config['observations']['slo_ms'])) for name in ('short','long')} if nominal else {}
    fraction=Fraction(str(w['long_fraction']))
    target=float((1-fraction)*exposure['short']+fraction*exposure['long']) if nominal else None
    exposure_count=sum(exposure[c['work_class']] for c in selected) if nominal else None
    grouped={(replica,name):[] for replica in ids for name in ('short','long')};service_by_replica={replica:0 for replica in ids}
    for c in selected:
        row=terminals.get(c['request_id'])
        if row is not None:
            grouped[(row['replica_id'],c['work_class'])].append(row)
            if row['start_offset_ns'] is not None: service_by_replica[row['replica_id']]+=row['service_duration_ns']
    total_service=sum(service_by_replica.values())
    classes=[];replica_rows=[]
    def stages(rows):
        started=[r for r in rows if r['start_offset_ns'] is not None]
        queue=[r['queue_duration_ns'] for r in started];service=[r['service_duration_ns'] for r in started]
        reason=physical_reason
        return dict(observed_terminals=len(rows),observed_started=len(started),observed_not_started=len(rows)-len(started),
            physical_outcomes={name:sum(r['outcome']==name for r in rows) for name in sorted({r['outcome'] for r in rows})},
            queue=_quantiles(queue,'replica_local_queue_duration_ns',reason),service=_quantiles(service,'replica_local_service_duration_ns',reason),
            observed_service_sum_ns=sum(service),service_sum_ns=None if reason else sum(service),null_reason=reason,
            sample_basis='all_started_physical_attempts_of_client_send_cohort_including_errors')
    for name in ('short','long'):
        source=[c for c in clients if c['work_class']==name];cohort=[c for c in selected if c['work_class']==name]
        client=summarize_cohort(source,expected_run_id=run_id,start_ns=start_ns,end_ns=end_ns,sent_count=len(cohort),slo_ns=slo,max_events=max_events)
        rows=[terminals[c['request_id']] for c in cohort if c['request_id'] in terminals];summary=stages(rows)
        reason=summary['null_reason'] or ('zero_total_service_time' if not total_service else None)
        classes.append(dict(work_class=name,client=client,physical=summary,
            attempted=None if any(c['request_id'] not in index for c in cohort) else sum(index[c['request_id']]['attempted'] for c in cohort),
            attempted_null_reason='missing_router_receipt' if any(c['request_id'] not in index for c in cohort) else None,
            without_physical=sum(c['request_id'] not in terminals for c in cohort),
            cohort_service_time_share=None if reason else summary['observed_service_sum_ns']/total_service,
            share_null_reason=reason))
        for replica in ids:
            group=grouped[(replica,name)];local=stages(group);denominator=service_by_replica[replica]
            why=local['null_reason'] or ('zero_replica_service_time' if not denominator else None)
            replica_rows.append(dict(replica_id=replica,work_class=name,physical=local,
                cohort_service_time_share=None if why else local['observed_service_sum_ns']/denominator,share_null_reason=why))
    sent=len(selected);errors=sum(c['outcome']!='success' for c in selected)
    violations=sum(c['outcome']!='success' or c['full_call_duration_ns']>slo for c in selected)
    return dict(schema_version=1,protocol_version=2,kind='physical_class_calculation',scope='descriptive_functional',
        research_results=False,source_verified=False,time_alignment_verified=False,run_id=run_id,
        status=status,null_reason=physical_reason,
        records_checked=checked,window=dict(start_ns=start_ns,end_ns=end_ns,closure='[start,end)'),
        physical_audit=audit,classes=classes,replicas=replica_rows,service_sum_ns=total_service if complete else None,
        overall=dict(sent=sent,error=errors,slo_violations=violations,error_fraction=errors/sent if sent else None,
            slo_violation_fraction=violations/sent if sent else None),
        nominal_requested_service_exposure=dict(target_fraction=target,observed_count=exposure_count,
            observed_fraction=None if not nominal or not sent else exposure_count/sent,
            null_reason='cpu_profile_has_no_duration_floor' if not nominal else 'zero_sent' if not sent else None,
            interpretation='configured_base_service_exposure_not_measured_client_SLO_floor'),
        time_window_occupancy=None,time_window_null_reason='not_estimated_from_unaligned_cohort_spans')


def analyze_physical_classes(reader,config,clients,run_id,start,end,*,max_events):
    if config['scenario'] not in ('E11','E11b') or config['workload']['distribution']!='mixture':
        return dict(status='not_applicable',null_reason='not_E11_mixture',research_results=False)
    physical={r['id']:reader.rows(r['id']+'.stdout') for r in config['replicas']['endpoints']}
    return class_diagnostics(clients,reader.rows('router.stdout','router-event'),physical,config=config,run_id=run_id,
        start_ns=start,end_ns=end,max_events=max_events)
