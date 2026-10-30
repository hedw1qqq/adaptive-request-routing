"""Bounded descriptive figure tables. Never infer scientific eligibility from a chart."""
import hashlib
import math
from copy import deepcopy
from urllib.parse import urlsplit

from analysis.run_inputs import CORE
from analysis.contrasts import _parts
from scripts.artifact_retention import index_bytes
from scripts.validate_contracts import require

PENDING={}
SUPPORTED=('V01','V02','V03','V04','V05','V06','V07','V08','V09','V10','V11','V12')
ENDPOINTS={'H1':('violation_difference','log_goodput_ratio','error_difference'),
    'H2':('log_native_ratio','log_native_conservative_ratio','error_difference'),
    'H3':('violation_difference','log_goodput_ratio','error_difference')}


def _finite(value):
    require(value is None or type(value) in (int,float) and math.isfinite(value),'nonfinite/invalid figure number')
    return value


def _append(rows,row):
    require(len(rows)<1000000,'figure table row bound')
    for key,v in row.items():
        if isinstance(v,str): require(len(v)<=(1<<20 if key.endswith('reason') or key in ('failures','unknown_gates','scientific_blockers') else 4096),'figure string bound')
        elif v is not None and type(v) in (int,float): _finite(v)
    rows.append(deepcopy(row))


def extract_tables(report):
    if report.get('kind')=='observed_overhead_calculation':return _overhead_tables(report)
    if report.get('kind')=='observed_calibration_calculation':return _calibration_tables(report)
    require(report['kind']=='observed_primary_batch_calculation' and report['research_results'] is False and
        report['scientific_conclusion'] is None,'expected descriptive analysis, not an approval input')
    tables={i:[] for i in SUPPORTED};contexts=[];seen=set();nominal=set();scheduled=True
    require(isinstance(report['batches'],list) and len(report['batches'])<=128,'batch figure bound')
    for batch in report['batches']:
        audit=batch['audit'];selected={run for group in batch['blocks'] if group['descriptive_attempt_selected']
            for run in group['member_run_ids']}
        for run,c in sorted(batch['run_calculations'].items()):
            require(run not in seen and len(seen)<4096,'duplicate/too many figure runs');seen.add(run)
            resolution=c['resolution'];m=c['measurement'];chosen=run in selected and c['status']=='descriptive_calculated'
            context=dict(run_id=run,batch_id=batch['batch_id'],selected=chosen,calculation_status=c['status'],
                raw_inventory_sha256=c['input_inventory_sha256'])
            if resolution is None:
                contexts.append(context);continue
            cfg=resolution['config'];cref=cfg['arrivals']['reference_capacity_rps'];rate=resolution['load_plan']['start_rate_rps']
            context.update(profile=cfg['workload']['profile'],scenario=cfg['scenario'],algorithm=cfg['algorithm'],variant=cfg['variant'],
                N=cfg['replicas']['count'],reference_capacity_rps=cref,rounded_start_rate_rps=rate,
                rounded_start_rate_over_Cref=None if not cref else rate/cref,
                normalized_config_sha256=hashlib.sha256(index_bytes(cfg)).hexdigest())
            contexts.append(context)
            common={k:context[k] for k in ('run_id','profile','scenario','algorithm','variant','selected')}
            _append(tables['V01'],_primary_capacity(batch['batch_id'],common,c,cfg))
            event_data=c.get('event_series')
            if event_data and event_data['status']=='calculated':
                _event_tables(tables,common,event_data,cfg)
            physical=c.get('physical_classes')
            if physical and physical['status'] in ('calculated','unavailable','invalid'): _class_tables(tables,common,physical,cfg)
            if m is not None:
                values=dict(full_call_p99_ms=None if m['full_call_success']['p99_ns'] is None else m['full_call_success']['p99_ns']/1000000,
                    native_http_p99_ms=None if m['native_http_success']['p99_ns'] is None else m['native_http_success']['p99_ns']/1000000,
                    goodput_rps=m['cohort_goodput_rps'],error_fraction=m['error_fraction'],slo_violation_fraction=m['slo_violation_fraction'])
                for endpoint,value in values.items():
                    _finite(value)
                    require(value is None or value>=0 and (not endpoint.endswith('fraction') or value<=1),'invalid per-run metric range')
                    reason=None if value is not None else m['native_http_success']['null_reason'] if endpoint.startswith('native') else 'empty_cohort_or_successes'
                    _append(tables['V10'],common|dict(endpoint=endpoint,value=_finite(value),null_reason=reason,
                        sent=m['counts']['sent'],success=m['counts']['success'],error=m['counts']['error']))
            transitions=c.get('transitions')
            if transitions and transitions['status']=='calculated':
                for event in transitions['events']:
                    for name,calc in event['variants'].items():
                        _append(tables['V07'],common|dict(event_id=event['event_id'],variant_boundary=name,status=calc['status'],
                            adaptation_s=None if calc['adaptation_time_ns'] is None else calc['adaptation_time_ns']/1000000000,
                            horizon_s=None if calc.get('horizon_ns') is None else calc['horizon_ns']/1000000000,
                            right_censored=calc.get('right_censored',False),null_reason=calc['null_reason'],
                            reference_stable=(calc.get('reference') or {}).get('stable'),clock_basis=event['timing_basis']))
        scheduled=scheduled and audit['gates']['schedule']['status']=='pass'
        for attempt in audit['attempts']:
            for slot in attempt['jobs']:
                nominal.add((batch['batch_id'],attempt['block_index'],slot['job_index']))
                run=slot['run_id'];bound=audit['runs'].get(run,{});v=bound.get('verification')
                states=[] if v is None else [v['gates'][k]['status'] for k in CORE]
                quality='unavailable' if not states else 'fail' if 'fail' in states else 'pass' if all(s=='pass' for s in states) else 'unavailable'
                failures=[] if v is None else [k+':'+','.join(g['reasons']) for k,g in sorted(v['gates'].items()) if g['status']=='fail']
                unknown=[] if v is None else [k for k,g in sorted(v['gates'].items()) if g['status']=='unknown']
                arrivals={} if v is None else v['observations'].get('arrival_counts',{})
                _append(tables['V11'],dict(batch_id=batch['batch_id'],block_index=attempt['block_index'],attempt=attempt['attempt'],
                    attempt_state=attempt['state'],job_index=slot['job_index'],slot_state=slot['state'],run_id=run,
                    retained=bound.get('retained'),core_quality=quality,descriptive_selected=run in selected if run is not None else False,
                    planned=arrivals.get('planned'),actual=arrivals.get('actual'),dropped=arrivals.get('dropped'),gap=arrivals.get('gap'),
                    counts_null_reason=None if arrivals else 'generator_counts_unavailable',failures=';'.join(failures),unknown_gates=';'.join(unknown),
                    verdict=slot.get('verdict'),receipt_status=None if v is None else v['receipt_status']))
    comparisons=report['comparisons'];require(set(comparisons)<=set(ENDPOINTS),'unknown primary comparison')
    for hypothesis,comparison in sorted(comparisons.items()):
        summary=comparison['variants'];variant_names=('nominal',) if hypothesis=='H2' else (
            'nominal','nominal_quantization','conditional_left','conditional_left_quantization','conditional_right','conditional_right_quantization')
        for variant in variant_names:
            for endpoint in ENDPOINTS[hypothesis]:
                common=dict(hypothesis=hypothesis,cell_key=comparison['cell_key'],variant=variant,endpoint=endpoint,
                    scale='ratio' if endpoint.startswith('log_') else 'fraction_difference',
                    window_s=300 if hypothesis=='H2' else 5 if hypothesis=='H1' else 60,
                    interval_name='native_http_duration_ns' if endpoint.startswith('log_native') else 'full_call_duration_ns',
                    available_n=comparison['available_n'],nominal_n=comparison['nominal_n'])
                for block in comparison['blocks']:
                    point=block['variants'][variant]['block'];effect=point['effects'][endpoint];value=_finite(effect['value'])
                    if value is not None and endpoint.startswith('log_'): value=_finite(math.exp(value))
                    _append(tables['V02'],common|dict(kind='paired_block',block_id=block['block_id'],value=value,
                        ci_lower=None,ci_upper=None,null_reason=effect['reason']))
                metric=None if summary is None else summary[variant]['effect_estimates'][endpoint]
                ci=None if metric is None else metric['ci95']
                _append(tables['V02'],common|dict(kind='aggregate',block_id=None,value=None if metric is None else _finite(metric['point']),
                    ci_lower=None if ci is None else _finite(ci['lower']),ci_upper=None if ci is None else _finite(ci['upper']),
                    null_reason=comparison['summary_null_reason'] if metric is None else metric['null_reason']))
        primary=ENDPOINTS[hypothesis][0];m=None if summary is None else summary['nominal']['effect_estimates'][primary]
        ci=None if m is None else m['ci95']
        _append(tables['V12'],dict(hypothesis=hypothesis,cell_key=comparison['cell_key'],available_n=comparison['available_n'],nominal_n=comparison['nominal_n'],
            endpoint=primary,effect=None if m is None else _finite(m['point']),ci_lower=None if ci is None else _finite(ci['lower']),
            ci_upper=None if ci is None else _finite(ci['upper']),numeric_rule=comparison['required_numeric_rule_satisfied'],
            scientific_conclusion=None,scientific_null_reason=comparison['scientific_null_reason'],
            summary_null_reason=comparison['summary_null_reason'],boundary_sensitive=comparison['boundary_sensitive'],
            scientific_blockers=';'.join(report['scientific_blockers'])))
    if report.get('secondary') is not None: _secondary_tables(tables,report['secondary'])
    require(sum(len(rows) for rows in tables.values())<=1000000,'aggregate figure table row bound')
    assigned={r['run_id']:r['core_quality'] for r in tables['V11'] if r['run_id'] is not None}
    return dict(tables=tables,contexts=contexts,pending=dict(PENDING),validity_counts=dict(
        nominal_slots=len(nominal) if scheduled else None,nominal_null_reason=None if scheduled else 'schedule_unverified',
        assigned_runs=len(assigned),core_pass=sum(v=='pass' for v in assigned.values()),core_fail=sum(v=='fail' for v in assigned.values()),
        core_unavailable=sum(v=='unavailable' for v in assigned.values()),attempt_slots=len(tables['V11'])),
        research_results=False,scientific_eligibility_verified=False)


def _capacity_metrics(measurement):
    if measurement is None:
        return dict(actual_send_rps=None,goodput_rps=None,full_call_p99_ms=None,error_fraction=None,slo_violation_fraction=None,
            sent=None,success=None,error=None,p99_null_reason='calculation_unavailable')
    _parts(measurement);counts=measurement['counts'];window=measurement['window'];duration=window['end_ns']-window['start_ns']
    p99=measurement['full_call_success']['p99_ns'];sent=counts['sent']
    return dict(actual_send_rps=sent*1000000000/duration,goodput_rps=counts['success']*1000000000/duration,
        full_call_p99_ms=None if p99 is None else p99/1000000,error_fraction=None if not sent else counts['error']/sent,
        slo_violation_fraction=None if not sent else counts['slo_violations']/sent,sent=sent,success=counts['success'],error=counts['error'],
        p99_null_reason=measurement['full_call_success']['null_reason'])


def _primary_capacity(batch_id,common,calculation,config):
    resolution=calculation['resolution'];plan=resolution['load_plan'];stages=config['arrivals']['stages']
    endpoint=plan.get('endpoint');origin=urlsplit(endpoint) if isinstance(endpoint,str) else None
    path='router' if origin is not None and origin.hostname=='router' and origin.path=='/v1/work' else 'unattested_endpoint'
    states=config.get('initial_states',[])
    healthy=not config.get('events') and all(s['state']==dict(available=True,service_multiplier=1,fail_probability=0) for s in states)
    known=path=='router' and len(stages)==1 and stages[0].get('transition')=='hold' and healthy and config['workload']['distribution']=='deterministic'
    controlled=deepcopy(config)
    for key in ('experiment_id','seeds'):controlled.pop(key,None)
    controlled['arrivals'].pop('start_rate_rps',None)
    for stage in controlled['arrivals']['stages']:stage.pop('rate_rps',None)
    controlled.get('observations',{}).pop('seed',None)
    measurement=calculation['measurement']
    row=common|dict(source_kind='primary_batch',batch_id=batch_id,path_kind=path,target_label=path,N=config['replicas']['count'],
        demand_mode=config['workload']['profile'],series_key=hashlib.sha256(index_bytes(dict(batch_id=batch_id,config=controlled,
            warmup_ns=None if measurement is None else measurement['window']['start_ns']))).hexdigest(),
        offered_rps=stages[0]['rate_rps'] if known else None,plottable=known and common['selected'] and measurement is not None,
        null_reason=None if known and common['selected'] and measurement is not None else 'unselected_or_not_constant_healthy_router_profile',
        raw_inventory_sha256=calculation['input_inventory_sha256'],qualified_capacity=False)
    return row|_capacity_metrics(measurement if row['plottable'] else None)


def _calibration_tables(report):
    require(report['scope']=='descriptive_calibration' and report['research_results'] is False and
        report['qualified_capacity'] is False and report['scientific_conclusion'] is None,'invalid calibration figure header')
    tables={i:[] for i in SUPPORTED};contexts=[];seen=set()
    require(isinstance(report['calibrations'],list) and 1<=len(report['calibrations'])<=32,'calibration figure run bound')
    for record in report['calibrations']:
        require(record['run_id'] not in seen and record['source_verified'] is record['precision_verified'] is
            record['resource_enforcement_verified'] is record['qualified_capacity'] is record['research_results'] is False,
            'invalid calibration identity/approval flags');seen.add(record['run_id'])
        key=record['series_key']
        require(isinstance(key,str) and len(key)==64 and all(c in '0123456789abcdef' for c in key) and
            record['path_kind'] in ('direct_single','direct_equal') and type(record['N']) is int and
            record['N']==(4 if record['path_kind']=='direct_equal' else 1) and
            type(record['offered_rps']) is int and 1<=record['offered_rps']<=4000,'invalid calibration series/path/rate')
        selected=record['status']=='calculated';m=record['measurement']
        require(selected==(m is not None),'calibration availability mismatch')
        row={k:record[k] for k in ('run_id','path_kind','target_label','N','profile','demand_mode','series_key','offered_rps',
            'status','null_reason','warmup_seconds','measurement_seconds','connection_rate_rps','clock_source')}
        row.update(source_kind='auxiliary_calibration',plottable=selected,qualified_capacity=False,
            raw_inventory_sha256=record['input_inventory_sha256'],input_config_sha256=record['inputs_sha256'])
        for key in ('planned','actual','terminal','dropped_iterations'):
            row['global_'+key]=None if record['generator_counts'] is None else record['generator_counts'][key]
        _append(tables['V01'],row|_capacity_metrics(m))
        contexts.append(dict(run_id=record['run_id'],profile=record['profile'],scenario='auxiliary_calibration',
            algorithm=record['path_kind'],N=record['N'],selected=selected,series_key=record['series_key'],
            input_config_sha256=record['inputs_sha256'],raw_inventory_sha256=record['input_inventory_sha256'],
            source_verified=False,resource_enforcement_verified=False))
    return dict(tables=tables,contexts=contexts,pending=dict(PENDING),validity_counts=dict(
        assigned_runs=len(seen),calculated_runs=sum(r['plottable'] for r in tables['V01']),
        unavailable_runs=sum(not r['plottable'] for r in tables['V01'])),research_results=False,scientific_eligibility_verified=False)


def _overhead_tables(report):
    require(report['scope']=='descriptive_overhead' and report['research_results'] is False and report['h5_eligible'] is False and
        report['qualified_overhead'] is False and report['scientific_conclusion'] is None,'invalid overhead figure header')
    records=report['overheads'];require(isinstance(records,list) and 1<=len(records)<=16,'overhead collection bound')
    tables={i:[] for i in SUPPORTED};contexts=[];seen=set();processes=set()
    fields={'elapsed_ns_per_op':'ns/op','process_cpu_ns_per_op':'cpu-ns/op','allocated_bytes_per_op':'B/op',
        'allocations_per_op':'allocs/op','pick_wait_ns_per_op':'pick-wait-ns/op'}
    for record in records:
        family=record.get('benchmark_family','policy');require(family in ('policy','accounting'),'invalid overhead family')
        section='lean_reference' if family=='accounting' else 'microbenchmark';pairs={}
        require(record['collection_id'] not in seen and all(record[k] is False for k in ('source_verified','precision_verified',
            'resource_enforcement_verified','qualified_overhead','research_results')),'invalid overhead approval/identity');seen.add(record['collection_id'])
        require(record['mode'] in ('functional_smoke','pilot','measurement') and
            record['performance_sample'] is (record['mode']!='functional_smoke' and record['status']=='calculated'),'invalid overhead mode/performance flag')
        require(type(record['observations']) is list and 1<=len(record['observations'])<=180,'overhead sample bound')
        common={k:record[k] for k in ('collection_id','series_key','mode','performance_sample','group_context','benchtime','gomaxprocs')}
        common['benchmark_family']=family
        common.update(raw_inventory_sha256=record['input_inventory_sha256'],input_config_sha256=record['plan_sha256'],
            environment_sha256=record['environment_sha256'],qualified_overhead=False)
        label='FUNCTIONAL SMOKE: NOT PERFORMANCE ESTIMATE' if record['mode']=='functional_smoke' else 'EXPLORATORY PILOT: NOT CONFIRMATORY' if record['mode']=='pilot' else 'DESCRIPTIVE MICROBENCHMARK: QUALIFICATION UNVERIFIED'
        contexts.append(common|dict(mode_label=label,limitations='process CPU includes runtime/GC/harness; Pick wait excludes Complete; static control is not HTTP or H5'))
        for sample in record['observations']:
            require(sample['policy'] in ('p2c_lif','p2c_peak_ewma','p2c_dae') and type(sample['n']) is int and sample['n'] in (4,32,128) and
                type(sample['concurrency']) is int and sample['concurrency'] in (1,64) and type(sample['available']) is bool,'invalid overhead sample')
            require(type(sample['block']) is int and 1<=sample['block']<=10 and sample['block_id']==record['collection_id']+':'+str(sample['block']),
                'invalid overhead block identity')
            if family=='accounting':
                expected=f"{record['collection_id']}:{sample['block']}:N{sample['n']}:C{sample['concurrency']}"
                require(sample['policy']=='p2c_lif' and sample.get('control') in ('full','lean') and sample.get('pair_id')==expected,
                    'invalid accounting control/pair identity')
                controls=pairs.setdefault(expected,set());require(sample['control'] not in controls,'duplicate accounting pair control');controls.add(sample['control'])
            else:require('control' not in sample and 'pair_id' not in sample,'accounting identity in policy sample')
            require(sample['available']==(sample['metrics'] is not None),'overhead availability mismatch')
            if sample['available']:
                require(type(sample['metrics']) is dict and {'ns/op','B/op','allocs/op','pick-wait-ns/op'}<=sample['metrics'].keys() and
                    sample['metrics'].keys()<={'ns/op','B/op','allocs/op','pick-wait-ns/op','cpu-ns/op'} and
                    all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in sample['metrics'].values()),'invalid overhead metric set')
            require(sample['process_id']==record['collection_id']+':'+sample['sample_id'] and sample['process_id'] not in processes,
                'invalid/duplicate overhead process identity');processes.add(sample['process_id'])
            if sample['available']:require(type(sample.get('iterations')) is int and sample['iterations']>0,'invalid overhead iterations')
            row=common|dict(section=section,sample_id=sample['sample_id'],process_id=sample['process_id'],
                block_id=sample['block_id'],algorithm=sample['policy'],N=sample['n'],concurrency=sample['concurrency'],
                control=sample.get('control'),pair_id=sample.get('pair_id'),
                iterations=sample.get('iterations'),plottable=sample['available'],null_reason=sample['reason'],mode_label=label)
            for field,unit in fields.items():
                value=None if sample['metrics'] is None else sample['metrics'].get(unit)
                require(value is None or type(value) in (int,float) and math.isfinite(value) and value>=0,'invalid overhead figure metric')
                row[field]=value
            _append(tables['V08'],row)
        if family=='accounting':require(all(c=={'full','lean'} for c in pairs.values()),'incomplete accounting pair')
        for missing in ('fast_http','microbenchmark' if family=='accounting' else 'lean_reference'):
            _append(tables['V08'],common|dict(section=missing,plottable=False,null_reason=missing+'_not_collected',
                N=None,concurrency=None,algorithm=None,sample_id=None,process_id=None,block_id=None,iterations=None,mode_label=label,
                control=None,pair_id=None,
                **{field:None for field in fields}))
    observed={section:any(r['section']==section and r['plottable'] for r in tables['V08']) for section in ('fast_http','lean_reference','microbenchmark')}
    return dict(tables=tables,contexts=contexts,pending=dict(PENDING),coverage={'V08':dict(
        microbenchmark='observed' if observed['microbenchmark'] else 'unavailable',lean_reference='observed' if observed['lean_reference'] else 'unavailable',
        performance_data_available=any(r['performance_sample'] for r in records),incomplete_sections=[k for k,v in observed.items() if not v])},validity_counts=dict(collections=len(records)),
        research_results=False,scientific_eligibility_verified=False)


def _event_tables(tables,common,data,config):
    start=data['start_ns'];relative=lambda ns:(ns-start)/1000000000
    for b in data['bins']:
        _append(tables['V03'],common|dict(kind='bin',start_s=relative(b['start_ns']),end_s=relative(b['end_ns']),
            center_s=(relative(b['start_ns'])+relative(b['end_ns']))/2,sent=b['sent'],success=b['success'],error=b['error'],
            target_mean_rps=_finite(b['target']['mean_rate_rps']),target_integral_numerator=b['target']['numerator'],
            target_integral_denominator=b['target']['denominator'],actual_send_rate_rps=b['actual_send_rate_rps'],
            cohort_goodput_rps=b['goodput_rps'],completion_throughput_rps=b['completion_throughput_rps'],
            completion_success_throughput_rps=b['completion_success_throughput_rps'],error_fraction=b['error_fraction'],
            slo_violation_fraction=b['slo_violation_fraction'],full_call_p95_ms=None if b['p95_ns'] is None else b['p95_ns']/1000000,
            full_call_p50_ms=None if b['p50_ns'] is None else b['p50_ns']/1000000,
            full_call_p99_ms=None if b['p99_ns'] is None else b['p99_ns']/1000000,null_reason=b['p99_null_reason'],partial_bin=b['partial_bin']))
    for b in data['boundaries']:
        _append(tables['V03'],common|dict(kind='conditional_event_band',event_id=b['event_id'],
            lower_s=relative(b['start_lower_ns']),upper_s=relative(b['start_upper_ns']),timing_basis=b['kind'],absolute_accuracy_verified=False))
    for b in data['first_age_markers']:
        _append(tables['V03'],common|dict(kind='conditional_age_band',event_id=b['event_id'],
            lower_s=relative(b['lower_ns']),upper_s=relative(b['upper_ns']),interpretation=b['interpretation'],absolute_accuracy_verified=False))
    for b in data['supplemental_windows']:
        stats=b['statistics'];n=None if stats is None else stats['sent']
        _append(tables['V03'],common|dict(kind='early_window',event_id=b['event_id'],from_t0_s=b['from_t0_s'],to_t0_s=b['to_t0_s'],
            status=b['status'],sent=n,success=None if stats is None else stats['success'],error=None if stats is None else stats['error'],
            slo_violation_fraction=None if not n else stats['slo_violations']/n,
            error_fraction=None if not n else stats['error']/n,null_reason=b['null_reason'] or ('zero_sent' if n==0 else None)))
    for b in data['replicas']:
        _append(tables['V04'],common|dict(start_s=relative(b['start_ns']),end_s=relative(b['end_ns']),replica_id=b['replica_id'],
            selection_share=_finite(b['selection_share']),shares_null_reason=b['shares_null_reason'],selected_count=b['selected_count'],
            age_active_count=b['age_active_count'],age_changes_winner_count=b['age_changes_winner_count'],
            total_reservations=b['total_reservations'],selected_n_before_mean=_finite(b['selected_n_before_mean']),
            selected_n_before_null_reason=b['selected_n_before_null_reason'],candidate_snapshots=b['candidate_snapshots'],
            candidate_inflight_mean=_finite(b['candidate_inflight_mean']),
            candidate_oldest_age_mean_ms=None if b['candidate_oldest_age_mean_ns'] is None else _finite(b['candidate_oldest_age_mean_ns'])/1000000,
            candidate_null_reason=b['candidate_null_reason'],sampling_basis=b['sampling_basis']))
    for d in data['distributions']:
        # Every class remains in the table; deterministic workloads need only the all-class curve.
        show=d['work_class']=='all' or config['workload']['distribution']=='mixture'
        base=common|dict(kind='client_ecdf',work_class=d['work_class'],show_class=show,interval_name=d['interval_name'],
            sent=d['sent'],success=d['success'],error=d['error'],error_fraction=d['error_fraction'],null_reason=d['null_reason'])
        if d['histogram'] is None:
            _append(tables['V05'],base|dict(duration_ns=None,count=None,cumulative_count=None,ecdf=None,ccdf=None));continue
        cumulative=0;last=-1
        for value,count in d['histogram']:
            require(type(value) is int and value>=0 and value>last and type(count) is int and count>0,'invalid grouped ECDF')
            cumulative+=count;last=value;require(cumulative<=d['success'],'ECDF count exceeds successes')
            _append(tables['V05'],base|dict(duration_ns=value,count=count,cumulative_count=cumulative,
                ecdf=cumulative/d['success'],ccdf=(d['success']-cumulative)/d['success']))
        require(cumulative==d['success'],'ECDF histogram omits successes')


def _secondary_tables(tables,data):
    require(data['kind']=='secondary_exploratory_calculation' and data['scope']=='exploratory' and data['research_results'] is False and
        data['scientific_eligibility_verified'] is False,'invalid secondary calculation header')
    for row in data['saturation']: _append(tables['V06'],row)
    from analysis.secondary import ENDPOINTS as secondary_endpoints
    for group in data['ablations']:
        common={k:group[k] for k in ('cell_key','contrast','algorithm','variant','baseline_variant','nominal_n')}
        common.update(scope='exploratory',interval_name='full_call_duration_ns',available_n=sum(p['status']=='calculated' for p in group['points']),
            missing_block_ids=','.join(map(str,group['missing_block_ids'])))
        for endpoint in secondary_endpoints:
            base=common|dict(endpoint=endpoint,scale='ratio' if endpoint.startswith('log_') else 'fraction_difference')
            for point in group['points']:
                effect=None if point['effects'] is None else point['effects'][endpoint];value=None if effect is None else effect['value']
                _append(tables['V09'],base|dict(kind='paired_block',block_id=point['block_id'],batch_id=point['batch_id'],
                    treatment_run_id=point['treatment_run_id'],comparator_run_id=point['comparator_run_id'],
                    status=point['status'],value=None if value is None else math.exp(value) if endpoint.startswith('log_') else _finite(value),
                    window_s=point.get('window_s'),treatment_policy=point.get('treatment_policy'),comparator_policy=point.get('comparator_policy'),
                    treatment_counts=point.get('treatment_counts'),comparator_counts=point.get('comparator_counts'),
                    null_reason=point['null_reason'] if effect is None else effect['reason']))
            summary=None if group['summary'] is None else group['summary'][endpoint];ci=None if summary is None else summary['ci95']
            _append(tables['V09'],base|dict(kind='aggregate',value=None if summary is None else _finite(summary['point']),
                ci_lower=None if ci is None else _finite(ci['lower']),ci_upper=None if ci is None else _finite(ci['upper']),
                null_reason=group['summary_null_reason'] if summary is None else summary['null_reason']))


def _class_tables(tables,common,data,config):
    require(data['kind']=='physical_class_calculation' and data['research_results'] is False and data['time_alignment_verified'] is False,
        'invalid physical class calculation header')
    exposure=data['nominal_requested_service_exposure'];overall=data['overall']
    for group in data['classes']:
        p=group['physical'];client=group['client']
        _append(tables['V05'],common|dict(kind='physical_class',show_class=False,work_class=group['work_class'],status=data['status'],
            interval_name='replica_local_queue_and_service_duration_ns',duration_ns=None,count=None,cumulative_count=None,ecdf=None,ccdf=None,
            client_sent=client['counts']['sent'],client_errors=client['counts']['error'],
            client_slo_violations=client['counts']['slo_violations'],physical_started=p['observed_started'],physical_not_started=p['observed_not_started'],
            physical_outcomes=p['physical_outcomes'],queue_n=p['queue']['n'],queue_null_reason=p['queue']['null_reason'],
            queue_p50_ms=None if p['queue']['p50_ns'] is None else p['queue']['p50_ns']/1000000,
            queue_p95_ms=None if p['queue']['p95_ns'] is None else p['queue']['p95_ns']/1000000,
            queue_p99_ms=None if p['queue']['p99_ns'] is None else p['queue']['p99_ns']/1000000,
            service_sum_ns=p['service_sum_ns'],cohort_service_time_share=group['cohort_service_time_share'],share_null_reason=group['share_null_reason'],
            overall_error_fraction=overall['error_fraction'],overall_slo_violation_fraction=overall['slo_violation_fraction'],
            nominal_target_exposure_fraction=exposure['target_fraction'],nominal_observed_exposure_fraction=exposure['observed_fraction'],
            nominal_exposure_null_reason=exposure['null_reason'],slo_ms=config['observations']['slo_ms'],
            null_reason=data['null_reason'],sample_basis=p['sample_basis']))
