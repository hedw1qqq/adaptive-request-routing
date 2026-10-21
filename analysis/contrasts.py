"""Conditional primary effect arithmetic. No source or scientific eligibility attestation."""
import math

from analysis.bootstrap import block_bootstrap
from analysis.precision import MAX_SAFE_NS
from scripts.validate_contracts import require,validate_document

DAE_POLICY=dict(tau_fast_ms=500,tau_slow_ms=5000,prior_ms=10,min_ms=.001,epsilon=.02,beta=.5)
PEAK_POLICY=dict(tau_ms=5000,epsilon=.02,beta=0)
WIDTHS=dict(H1=5000000000,H2=300000000000,H3=60000000000)
EFFECTS=('violation_difference','error_difference','log_goodput_ratio','log_native_ratio','log_native_conservative_ratio')


def _header(kind):
    return dict(schema_version=1,protocol_version=2,kind=kind,scope='calculation_only',research_results=False)


def check_pair_configurations(hypothesis,treatment,comparator):
    require(hypothesis in WIDTHS,'unknown hypothesis')
    for config in (treatment,comparator): validate_document('config',config)
    require((treatment['algorithm'],treatment['variant'])==('p2c_dae','default'),'treatment must be default DAE')
    expected=('p2c_peak_ewma','default') if hypothesis=='H3' else ('p2c_dae','no_age')
    require((comparator['algorithm'],comparator['variant'])==expected,'wrong primary comparator')
    require(treatment['policy']==DAE_POLICY and comparator['policy']==
            (PEAK_POLICY if hypothesis=='H3' else DAE_POLICY|dict(beta=0)),'nondefault primary policy parameters')
    scenario='E01' if hypothesis=='H2' else 'E05a'
    require(all(c['scenario']==scenario and c['workload']['profile']=='delay' and c['replicas']['count']==4
                for c in (treatment,comparator)),'wrong primary cell metadata')
    excluded={'algorithm','variant','policy'}
    require({k:v for k,v in treatment.items() if k not in excluded}==
            {k:v for k,v in comparator.items() if k not in excluded},'common pair configuration differs')
    return _header('pair_configuration_agreement')|dict(hypothesis=hypothesis,configuration_agreement=True,
        source_verified=False,job_identity_verified=False,protocol_prerequisites_verified=False)


def _quantile_sample(sample,n,interval,*,unavailable=False):
    require(sample['interval_name']==interval and type(sample['n']) is int and sample['n']==n,'wrong interval/sample size')
    values=[sample['p'+str(p)+'_ns'] for p in (50,95,99)]
    if not n or unavailable:
        require(all(v is None for v in values) and isinstance(sample['null_reason'],str) and sample['null_reason'],
                'missing quantiles need explicit reason')
    else:
        require(sample['null_reason'] is None and all(type(v) is int and 0<=v<=MAX_SAFE_NS for v in values) and
                values==sorted(values),'invalid/misordered duration quantiles')


def _parts(cohort):
    require(cohort['kind']=='client_cohort_calculation' and cohort['scope']=='calculation_only' and
            type(cohort['schema_version']) is int and cohort['schema_version']==1 and
            type(cohort['protocol_version']) is int and cohort['protocol_version']==2 and cohort['research_results'] is False and
            cohort['supplied_send_count_verified'] is False,'invalid/unattested cohort calculation')
    window=cohort['window'];counts=cohort['counts'];native=cohort['native_http_success']
    require(all(type(window[k]) is int and window[k]>=0 for k in ('start_ns','end_ns')) and
            window['end_ns']>window['start_ns'] and window['closure']=='[start,end)','invalid paired window')
    require(all(type(counts[k]) is int and 0<=counts[k]<=10000000 for k in
            ('sent','terminal','success','error','slo_violations')),'invalid paired counters')
    require(counts['sent']==counts['terminal']==counts['success']+counts['error'] and
            counts['error']<=counts['slo_violations']<=counts['sent'],'inconsistent cohort counters')
    require(type(cohort['slo_ns']) is int and cohort['slo_ns']>0 and
            isinstance(cohort['run_id'],str) and 1<=len(cohort['run_id'])<=64,'invalid cohort identity/SLO')
    _quantile_sample(cohort['full_call_success'],counts['success'],'full_call_duration_ns')
    _quantile_sample(cohort['full_call_terminal'],counts['terminal'],'full_call_duration_ns')
    require(native['interval_name']=='native_http_duration_ns' and all(type(native[k]) is int and native[k]>=0
            for k in ('n','observed','missing')) and native['n']==native['observed'] and
            native['observed']+native['missing']==counts['success'],'inconsistent native sample counts')
    _quantile_sample(native,native['observed'],'native_http_duration_ns',unavailable=bool(native['missing']))
    q=native['p99_ns']
    if counts['success']==0 or native['missing']:
        require(q is None and isinstance(native['null_reason'],str) and native['null_reason'],'missing native quantile needs reason')
    else:
        require(type(q) is int and 0<=q<=MAX_SAFE_NS and native['null_reason'] is None,'invalid native quantile')
    return counts,window['end_ns']-window['start_ns'],q


def _effect(value,reason=None): return dict(value=value,reason=reason if value is None else None)


def _difference(a,n,b,m):
    return _effect((a*m-b*n)/(n*m)) if n and m else _effect(None,'zero_sent')


def _log_ratio(numerator,denominator):
    # Avoid cancellation of logarithms for the ratios close to one used by H2.
    if abs(numerator-denominator)*2<=denominator:
        return math.log1p((numerator-denominator)/denominator)
    return math.log(numerator)-math.log(denominator)


def paired_effects(block_id,treatment,comparator,*,native_error_bound_ns=None):
    require(type(block_id) is int and 1<=block_id<=2**64-1,'invalid block ID')
    require(native_error_bound_ns is None or type(native_error_bound_ns) is int and
            0<=native_error_bound_ns<=MAX_SAFE_NS,'invalid native error bound')
    t,width,qt=_parts(treatment);c,other,qc=_parts(comparator)
    require(treatment['run_id']!=comparator['run_id'] and width==other and treatment['slo_ns']==comparator['slo_ns'],
            'pair identity/window/SLO mismatch')
    roles=(treatment['sensitivity_role'],comparator['sensitivity_role'])
    require(roles in ((None,None),('treatment','comparator')),'inconsistent sensitivity roles')
    if roles==(None,None):
        require(treatment['sensitivity_ns'] is None and comparator['sensitivity_ns'] is None,'unexpected sensitivity bound')
    else: require(treatment['sensitivity_ns']==comparator['sensitivity_ns']==1000000,'wrong full-call sensitivity bound')
    effects=dict(violation_difference=_difference(t['slo_violations'],t['sent'],c['slo_violations'],c['sent']),
        error_difference=_difference(t['error'],t['sent'],c['error'],c['sent']),
        log_goodput_ratio=_effect(_log_ratio(t['success'],c['success'])) if t['success'] and c['success'] else _effect(None,'zero_goodput'))
    if qt is None or qc is None or qt<=0 or qc<=0:
        effects['log_native_ratio']=_effect(None,'missing_or_nonpositive_native_quantile')
        effects['log_native_conservative_ratio']=_effect(None,'missing_or_nonpositive_native_quantile')
    else:
        effects['log_native_ratio']=_effect(_log_ratio(qt,qc))
        if native_error_bound_ns is None: conservative=_effect(None,'native_error_bound_unknown')
        elif qc<=native_error_bound_ns: conservative=_effect(None,'nonpositive_conservative_denominator')
        else: conservative=_effect(_log_ratio(qt+native_error_bound_ns,qc-native_error_bound_ns))
        effects['log_native_conservative_ratio']=conservative
    return _header('paired_contrast_calculation')|dict(block=dict(block_id=block_id,effects=effects),
        treatment_run_id=treatment['run_id'],comparator_run_id=comparator['run_id'],window_duration_ns=width,
        treatment_window=dict(treatment['window']),comparator_window=dict(comparator['window']),slo_ns=treatment['slo_ns'],
        sensitivity_variant='nominal' if roles==(None,None) else 'full_call_quantization',
        native_error_bound_ns=native_error_bound_ns,pair_identity_verified=False,precision_evidence_verified=False)


def contrast_summary(hypothesis,pairs,*,resamples=10000,seed=91001):
    require(hypothesis in WIDTHS,'unknown hypothesis')
    rows=[];variants=set()
    for pair in pairs:
        require(len(rows)<64 and pair['kind']=='paired_contrast_calculation' and pair['scope']=='calculation_only' and
                type(pair['schema_version']) is int and pair['schema_version']==1 and
                type(pair['protocol_version']) is int and pair['protocol_version']==2 and
                pair['research_results'] is False and pair['pair_identity_verified'] is False and
                pair['window_duration_ns']==WIDTHS[hypothesis] and pair['slo_ns']==100000000 and
                set(pair['block']['effects'])==set(EFFECTS),'invalid primary contrast calculation')
        require(pair['sensitivity_variant'] in ('nominal','full_call_quantization'),'unknown sensitivity variant')
        variants.add(pair['sensitivity_variant']);rows.append(pair['block'])
    require(len(variants)<=1 and (hypothesis!='H2' or variants<={'nominal'}),'mixed/invalid primary sensitivity variants')
    bootstrap=block_bootstrap(rows,resamples=resamples,seed=seed)
    criteria={}
    def criterion(name,endpoint,side,threshold,inclusive=False,ratio=False):
        metric=bootstrap['metrics'].get(endpoint,{})
        bounds=metric.get('family_bounds');value=None if bounds is None else bounds[side]
        satisfied=None if value is None else (value>=threshold if inclusive and side=='lower' else
            value<=threshold if inclusive else value<threshold)
        criteria[name]=dict(satisfied=satisfied,bound=None if value is None else math.exp(value) if ratio else value,
            threshold=math.exp(threshold) if ratio else threshold,relation='>=' if inclusive and side=='lower' else '<=' if inclusive else '<',
            null_reason='endpoint_unavailable' if value is None else None)
    if hypothesis=='H2':
        criterion('primary','log_native_ratio','upper',math.log1p(.05),ratio=True)
        criterion('conservative_native','log_native_conservative_ratio','upper',math.log1p(.05),ratio=True)
    else:
        criterion('primary','violation_difference','upper',0)
        criterion('goodput_guard','log_goodput_ratio','lower',math.log1p(-.02),inclusive=True,ratio=True)
    criterion('error_guard','error_difference','upper',.005,inclusive=True)
    estimates={}
    for name,metric in bootstrap['metrics'].items():
        ratio=name.startswith('log_')
        estimates[name]=dict(scale='ratio' if ratio else 'fraction_difference',
            point=None if metric['point_estimate'] is None else math.exp(metric['point_estimate']) if ratio else metric['point_estimate'],
            ci95=None if metric['ci95'] is None else {k:math.exp(v) if ratio else v for k,v in metric['ci95'].items()},
            family_bounds=None if metric['family_bounds'] is None else {k:math.exp(v) if ratio else v for k,v in metric['family_bounds'].items()},
            null_reason=metric['null_reason'])
    statuses=[c['satisfied'] for c in criteria.values()]
    point=bootstrap['metrics'].get('violation_difference',{}).get('point_estimate')
    practical=None if hypothesis=='H2' or point is None else point<-.005
    return _header('primary_contrast_rule_calculation')|dict(hypothesis=hypothesis,analysis_variant=next(iter(variants),'nominal'),
        bootstrap=bootstrap,effect_estimates=estimates,criteria=criteria,
        numeric_rule_satisfied=None if any(s is None for s in statuses) else all(statuses),
        practical_effect_threshold_exceeded=practical,practical_effect_null_reason='not_applicable' if hypothesis=='H2' else
            'primary_unavailable' if practical is None else None,
        scientific_conclusion=None,scientific_conclusion_null_reason='source_precision_protocol_prerequisites_not_evaluated',
        comparison_roles_verified=False,precision_evidence_verified=False,h1_eligible=False,h2_eligible=False,h3_eligible=False)
