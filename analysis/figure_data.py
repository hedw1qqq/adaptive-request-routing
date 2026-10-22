"""Bounded descriptive figure tables. Never infer scientific eligibility from a chart."""
import hashlib
import math
from copy import deepcopy

from analysis.run_inputs import CORE
from scripts.artifact_retention import index_bytes
from scripts.validate_contracts import require

PENDING={'V01':'calibration_adapter_not_implemented','V03':'event_series_adapter_not_implemented',
    'V04':'replica_heatmap_adapter_not_implemented','V05':'raw_ecdf_adapter_not_implemented',
    'V06':'saturation_adapter_not_implemented','V08':'overhead_adapter_not_implemented','V09':'ablation_adapter_not_implemented'}
SUPPORTED=('V02','V07','V10','V11','V12')
ENDPOINTS={'H1':('violation_difference','log_goodput_ratio','error_difference'),
    'H2':('log_native_ratio','log_native_conservative_ratio','error_difference'),
    'H3':('violation_difference','log_goodput_ratio','error_difference')}


def _finite(value):
    require(value is None or type(value) in (int,float) and math.isfinite(value),'nonfinite/invalid figure number')
    return value


def _append(rows,row):
    require(len(rows)<100000,'figure table row bound')
    for key,v in row.items():
        if isinstance(v,str): require(len(v)<=(1<<20 if key.endswith('reason') or key in ('failures','unknown_gates','scientific_blockers') else 4096),'figure string bound')
        elif v is not None and type(v) in (int,float): _finite(v)
    rows.append(deepcopy(row))


def extract_tables(report):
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
    require(sum(len(rows) for rows in tables.values())<=100000,'aggregate figure table row bound')
    assigned={r['run_id']:r['core_quality'] for r in tables['V11'] if r['run_id'] is not None}
    return dict(tables=tables,contexts=contexts,pending=dict(PENDING),validity_counts=dict(
        nominal_slots=len(nominal) if scheduled else None,nominal_null_reason=None if scheduled else 'schedule_unverified',
        assigned_runs=len(assigned),core_pass=sum(v=='pass' for v in assigned.values()),core_fail=sum(v=='fail' for v in assigned.values()),
        core_unavailable=sum(v=='unavailable' for v in assigned.values()),attempt_slots=len(tables['V11'])),
        research_results=False,scientific_eligibility_verified=False)
