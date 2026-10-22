"""Fresh canonical secondary calculations. Exploratory, never scientific approval."""
from copy import deepcopy
import hashlib
import math

from analysis.bootstrap import block_bootstrap
from analysis.contrasts import DAE_POLICY,PEAK_POLICY,paired_effects,_log_ratio,_parts
from scripts.validate_contracts import require,validate_document
from scripts.artifact_retention import index_bytes

G3={('p2c_lif','default'),('p2c_dae','default'),('p2c_peak_ewma','default')}
ENDPOINTS=('violation_difference','error_difference','log_goodput_ratio','log_full_call_p99_ratio')


def _metadata(batch,run,calculation):
    bound=batch['audit']['runs'].get(run,{})
    require(bound.get('binding',{}).get('status')=='pass','canonical run binding unavailable')
    canonical=bound.get('canonical_job');require(canonical is not None,'canonical job unavailable')
    validate_document('job-resolution',canonical)
    resolution=calculation['resolution'];require(resolution is not None,'raw resolution unavailable')
    for key in ('config','load_plan','measurement_start_offset_ms','measurement_end_offset_ms'):
        require(resolution[key]==canonical[key],'canonical/raw resolution differs')
    job=canonical['job'];config=canonical['config']
    require(job['algorithm']==config['algorithm'] and job['variant']==config['variant'] and
        job['scenario']==config['scenario'] and job['profile']==config['workload']['profile'] and
        job['seeds']==config['seeds'] and config['replicas']['count']==4,'secondary job/config identity differs')
    block=job['block'];require(job['seeds']==dict(workload=block,routing=block+100000,fault=block+200000,order=block+300000) and
        config['observations']['seed']==block+400000,'secondary block seeds differ')
    start=canonical['measurement_start_offset_ms'];end=canonical['measurement_end_offset_ms']
    require(start==canonical['plan']['warmup_seconds']*1000 and end-start==job['measurement_seconds']*1000,'secondary phases differ')
    m=calculation['measurement']
    require(m is not None and m['window']['start_ns']==start*1000000 and m['window']['end_ns']==end*1000000,
        'secondary cohort window differs')
    require(canonical['load_plan']['run_id']==run==m['run_id'],'secondary run identity differs')
    require(config['observations']['slo_ms']==100 and m['slo_ns']==100000000,'secondary SLO differs')
    _parts(m)
    return canonical


def _specs(scenario):
    specs=[]
    if scenario in ('E01','E03','E04','E05a','E07','E11'):
        specs.append(('dae_no_age','p2c_dae','no_age','S1','S1',None))
    if scenario in ('E05a','E07','E11'):
        specs.append(('peak_with_age','p2c_peak_ewma','with_age','S4a','S1',None))
    if scenario in ('E07','E08'):
        specs.append(('dae_single','p2c_dae','single','S4b','S2' if scenario=='E08' else 'S1',5))
    if scenario=='E07':
        for algorithm in ('p2c_dae','p2c_peak_ewma'):
            specs.append((algorithm+'_no_explore',algorithm,'no_explore','S4c','S1',5))
    return specs


def _policy(algorithm,variant):
    if algorithm=='p2c_lif' and variant=='default': return {}
    base=DAE_POLICY if algorithm=='p2c_dae' else PEAK_POLICY
    changes={'no_age':dict(beta=0),'single':dict(tau_slow_ms=500),'with_age':dict(beta=.5),'no_explore':dict(epsilon=0)}
    return base|changes.get(variant,{})


def _paired(spec,treatment,comparator,block,cell):
    name,algorithm,variant,series,baseline_series,_=spec
    t,c=treatment['meta'],comparator['meta'];a,b=t['job'],c['job']
    require(treatment['calculation']['status']==comparator['calculation']['status']=='descriptive_calculated','paired calculation unavailable')
    require((a['algorithm'],a['variant'],a['series'])==(algorithm,variant,series) and
        (b['algorithm'],b['variant'],b['series'])==(algorithm,'default',baseline_series),'wrong ablation roles/series')
    common=('cell_key','profile','scenario','block','seeds','order_stratum','measurement_seconds','e09_alpha')
    require(all(a[k]==b[k] for k in common) and a['block']==block,'ablation job pairing differs')
    require(a['cell_key']==cell and cell=='delay/'+a['scenario'] and
        a['measurement_seconds']=={'E07':360,'E08':480}.get(a['scenario'],300),'ablation cell/duration differs')
    require(t['plan']==c['plan'] and t['template_config_sha256']==c['template_config_sha256'],'ablation plan/template differs')
    require({k:v for k,v in t['load_plan'].items() if k!='run_id'}==
        {k:v for k,v in c['load_plan'].items() if k!='run_id'},'ablation loads differ')
    x,y=t['config'],c['config'];exclude={'variant','policy'}
    require({k:v for k,v in x.items() if k not in exclude}=={k:v for k,v in y.items() if k not in exclude},'ablation common configuration differs')
    require(x['policy']==_policy(algorithm,variant) and y['policy']==_policy(algorithm,'default'),'ablation policy differs from registered change')
    tm,cm=treatment['calculation']['measurement'],comparator['calculation']['measurement']
    pair=paired_effects(block,tm,cm);effects={k:pair['block']['effects'][k] for k in ENDPOINTS if k!='log_full_call_p99_ratio'}
    qt,qc=tm['full_call_success']['p99_ns'],cm['full_call_success']['p99_ns']
    effects['log_full_call_p99_ratio']=dict(value=None,reason='missing_or_nonpositive_full_call_quantile') if not qt or not qc else dict(value=_log_ratio(qt,qc),reason=None)
    return dict(effects=effects,window_s=a['measurement_seconds'],metadata_agreement=True,
        treatment_counts=dict(tm['counts']),comparator_counts=dict(cm['counts']),
        treatment_policy=deepcopy(x['policy']),comparator_policy=deepcopy(y['policy']),
        template_config_sha256=t['template_config_sha256'])


def calculate_secondary(batches,*,structural_failure=False,resamples=10000,seed=91001):
    """Consume already-audited whole attempts; no IO or source/measurement attestation."""
    require(isinstance(batches,list) and len(batches)<=128,'secondary batch bound')
    require(type(resamples) is int and 1<=resamples<=10000 and type(seed) is int and 0<=seed<=2**64-1,'invalid secondary bootstrap options')
    members={};primary_counts=set();plans=set();templates={};saturation=[];saturation_slots=set();groups={}
    for batch in batches:
        for run,calculation in batch['run_calculations'].items():
            require(len(members)<4096 and run not in members,'duplicate/bounded secondary run')
            entry=dict(run_id=run,calculation=calculation,meta=None,null_reason=None)
            try:
                entry['meta']=_metadata(batch,run,calculation);primary_counts.add(entry['meta']['plan']['primary_blocks'])
                plans.add(hashlib.sha256(index_bytes(entry['meta']['plan'])).hexdigest())
                templates.setdefault(entry['meta']['job']['profile'],set()).add(entry['meta']['template_config_sha256'])
            except (ValueError,KeyError,TypeError): entry['null_reason']='canonical_metadata_or_cohort_invalid'
            members[run]=entry
    nominal=next(iter(primary_counts)) if len(primary_counts)==1 else None
    structural_failure=structural_failure or len(plans)>1 or any(len(v)>1 for v in templates.values())
    for batch in batches:
        for block in batch['blocks']:
            require(len(block['member_run_ids'])<=32,'secondary method bound')
            selected=block['descriptive_attempt_selected'] and not structural_failure
            methods={}
            for run in block['member_run_ids']:
                entry=members.get(run)
                if entry is None: continue
                calc=entry['calculation'];resolution=calc['resolution']
                if resolution is None: continue
                config=resolution['config'];role=(config['algorithm'],config['variant'])
                methods.setdefault(role,[]).append(entry)
                if config['scenario']!='E09': continue
                slot=(block['cell_key'],block['block_id'],role)
                require(slot not in saturation_slots,'duplicate saturation cell/block/method');saturation_slots.add(slot)
                row=dict(run_id=run,batch_id=batch['batch_id'],cell_key=block['cell_key'],block_id=block['block_id'],
                    profile=config['workload']['profile'],scenario='E09',algorithm=role[0],variant=role[1],selected=False,
                    status='unavailable',null_reason=entry['null_reason'],intended_alpha=None,actual_measurement_rps=None,
                    actual_measurement_over_Cref=None,e09_rates=None,e09_source=None,registration_sha256=None,preliminary=None,
                    full_call_p99_ms=None,goodput_rps=None,error_fraction=None,slo_violation_fraction=None)
                try:
                    meta=entry['meta'];require(meta is not None,'metadata unavailable');job=meta['job'];plan=meta['plan']
                    rates=plan['e09_rates'];alpha=job['e09_alpha'];arrivals=config['arrivals'];stages=arrivals['stages'];cref=arrivals['reference_capacity_rps']
                    require(job['series']=='S3' and job['profile']=='delay' and role in G3 and 2001<=job['block']<=2005 and
                        job['cell_key']==block['cell_key'] and job['block']==block['block_id'] and job['measurement_seconds']==300,
                        'wrong saturation cell/method')
                    require(config['policy']==({} if role[0]=='p2c_lif' else _policy(role[0],'default')),'nondefault saturation policy')
                    require(len(rates)==3 and all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in rates) and
                        rates[0]<rates[1]<rates[2] and alpha in rates,'invalid declared saturation grid')
                    require(len(stages)==1 and stages[0].get('transition','hold')=='hold' and stages[0]['duration_s']==300 and
                        type(stages[0]['rate_rps']) is int and stages[0]['rate_rps']>0 and
                        arrivals.get('start_rate_rps',stages[0]['rate_rps'])==stages[0]['rate_rps'] and cref>0,'nonconstant saturation measurement load')
                    m=calc['measurement'];rate=stages[0]['rate_rps']
                    row.update(intended_alpha=alpha,actual_measurement_rps=rate,actual_measurement_over_Cref=rate/cref,
                        e09_rates=list(rates),e09_source=deepcopy(plan['e09_source']),registration_sha256=plan['registration_sha256'],
                        preliminary=plan['preliminary'],reference_capacity_rps=cref,full_call_p99_ms=None if
                        m['full_call_success']['p99_ns'] is None else m['full_call_success']['p99_ns']/1000000,
                        goodput_rps=m['cohort_goodput_rps'],error_fraction=m['error_fraction'],slo_violation_fraction=m['slo_violation_fraction'],
                        counts=dict(m['counts']),selected=selected and calc['status']=='descriptive_calculated',
                        status='calculated',null_reason=None)
                except (ValueError,KeyError,TypeError): row['null_reason']='canonical_saturation_metadata_invalid'
                require(len(saturation)<512,'saturation point bound');saturation.append(row)
            parts=block['cell_key'].split('/')
            if len(parts)!=2 or parts[0]!='delay': continue
            for spec in _specs(parts[1]):
                name,algorithm,variant,_,_,fixed=spec;n=fixed or nominal
                if n is not None and not 2001<=block['block_id']<2001+n: continue
                key=(block['cell_key'],name)
                if key not in groups:
                    require(len(groups)<64,'ablation group bound')
                    groups[key]=dict(cell_key=key[0],contrast=name,algorithm=algorithm,variant=variant,baseline_variant='default',
                        nominal_n=n,points={},scope='exploratory',research_results=False)
                point=dict(block_id=block['block_id'],batch_id=batch['batch_id'],status='unavailable',null_reason='whole_attempt_not_selected',
                    treatment_run_id=None,comparator_run_id=None,effects=None)
                require(block['block_id'] not in groups[key]['points'],'duplicate ablation cell/block')
                groups[key]['points'][block['block_id']]=point
                t,c=methods.get((algorithm,variant),[]),methods.get((algorithm,'default'),[])
                if len(t)==1: point['treatment_run_id']=t[0]['run_id']
                if len(c)==1: point['comparator_run_id']=c[0]['run_id']
                if not selected: continue
                try:
                    require(len(t)==len(c)==1,'ablation method missing/duplicate')
                    require(t[0]['meta'] is not None and c[0]['meta'] is not None,'ablation metadata missing')
                    point.update(_paired(spec,t[0],c[0],block['block_id'],block['cell_key']),status='calculated',null_reason=None)
                except (ValueError,KeyError,TypeError): point['null_reason']='ablation_pair_metadata_or_cohort_invalid'
    for row in saturation:
        ids=sorted({r['block_id'] for r in saturation if r['selected'] and
            (r['cell_key'],r['algorithm'],r['variant'])==(row['cell_key'],row['algorithm'],row['variant'])})
        row.update(nominal_n=5 if row['status']=='calculated' else None,available_block_ids=ids,available_n=len(ids))
    ablations=[]
    for key,group in sorted(groups.items()):
        n=group['nominal_n'];points=group.pop('points');ids=[] if n is None else list(range(2001,2001+n))
        missing=[i for i in ids if i not in points or points[i]['status']!='calculated'];summary=None
        reason='batch_structure_invalid' if structural_failure else 'canonical_nominal_sample_unavailable' if n is None else 'incomplete_nominal_blocks' if missing else None
        if reason is None:
            bootstrap=block_bootstrap([dict(block_id=i,effects=points[i]['effects']) for i in ids],resamples=resamples,seed=seed)
            summary={}
            for endpoint,m in bootstrap['metrics'].items():
                transform=math.exp if endpoint.startswith('log_') else lambda x:x
                summary[endpoint]=dict(point=None if m['point_estimate'] is None else transform(m['point_estimate']),
                    ci95=None if m['ci95'] is None else {k:transform(v) for k,v in m['ci95'].items()},null_reason=m['null_reason'])
        group.update(points=[points[i] for i in sorted(points)],missing_block_ids=missing,summary=summary,summary_null_reason=reason,
            expected_block_ids=ids,resamples=resamples,seed=seed,scientific_conclusion=None)
        ablations.append(group)
    saturation.sort(key=lambda r:(r['cell_key'],r['algorithm'],r['variant'],r['block_id'],r['run_id']))
    return dict(kind='secondary_exploratory_calculation',scope='exploratory',research_results=False,scientific_eligibility_verified=False,
        saturation=saturation,ablations=ablations)
