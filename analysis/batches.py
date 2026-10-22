"""Fresh whole-attempt primary analysis. Metadata agreement is not scientific attestation."""
import hashlib
from pathlib import Path

from analysis.contrasts import check_pair_configurations,paired_effects,contrast_summary
from analysis.run_inputs import analyze_run,CORE
from analysis.evidence import OPTIONS,PROOF_GATES,preflight,guard_batch_evidence,provenance
from analysis.secondary import calculate_secondary
from scripts.artifact_retention import inventory,index_bytes,limits
from scripts.batch_verification import verify_batch,BatchReader,plan_bytes_for_report
from scripts.validate_contracts import require
from scripts.verify_run import parse_document

STRUCTURE=('integrity','schedule','ledger','run_binding','canonical_plan_binding','prepared_inputs')
BOUNDARIES=('nominal','conditional_left','conditional_right')
VARIANTS=tuple(value for name in BOUNDARIES for value in (name,name+'_quantization'))
ROLES=(('p2c_dae','default'),('p2c_dae','no_age'),('p2c_peak_ewma','default'),('p2c_lif','default'))


def _expected(plan):
    n=plan['primary_blocks'];ids=list(range(2001,2001+n));expected={}
    for hypothesis,scenario in [('H1','E05a'),('H2','E01'),('H3','E05a')]:
        jobs=[j for j in plan['jobs'] if j['series']=='S1' and j['profile']=='delay' and j['scenario']==scenario]
        require({j['block'] for j in jobs}==set(ids) and len(jobs)==n*4,'incomplete nominal primary plan')
        for block in ids:
            members=[j for j in jobs if j['block']==block]
            require({(j['algorithm'],j['variant']) for j in members}==set(ROLES) and
                all(j['cell_key']=='delay/'+scenario and j['measurement_seconds']==300 for j in members),
                'wrong primary plan roles/cell/duration')
        expected[hypothesis]=dict(cell_key='delay/'+scenario,block_ids=ids,nominal_n=n)
    return expected


def _pair_metadata(hypothesis,treatment,comparator):
    check_pair_configurations(hypothesis,treatment['config'],comparator['config'])
    common=('cell_key','profile','scenario','block','seeds','order_stratum','measurement_seconds')
    a,b=treatment['job'],comparator['job']
    require(all(a[k]==b[k] for k in common) and a['series']==b['series']=='S1','primary job pairing differs')
    require(treatment['plan']==comparator['plan'] and treatment['template_config_sha256']==comparator['template_config_sha256'],
        'pair plan/template differs')
    require({k:v for k,v in treatment['load_plan'].items() if k!='run_id'}==
        {k:v for k,v in comparator['load_plan'].items() if k!='run_id'},'paired load differs')
    for resolution in (treatment,comparator):
        j=resolution['job'];c=resolution['config']
        require(j['algorithm']==c['algorithm'] and j['variant']==c['variant'] and j['profile']==c['workload']['profile'] and
            j['scenario']==c['scenario'] and j['seeds']==c['seeds'] and c['observations']['seed']==j['block']+400000,
            'job/config identity differs')
        require(j['seeds']==dict(workload=j['block'],routing=j['block']+100000,fault=j['block']+200000,order=j['block']+300000),
            'job/block seeds differ')
        require(resolution['measurement_start_offset_ms']==resolution['plan']['warmup_seconds']*1000 and
            resolution['measurement_end_offset_ms']==resolution['measurement_start_offset_ms']+j['measurement_seconds']*1000,
            'job phase identity differs')
    return dict(metadata_agreement=True,**{key:a[key] for key in common})


def _summarize(hypothesis,spec,blocks,*,resamples,seed,structural_failure=False):
    variants=('nominal',) if hypothesis=='H2' else VARIANTS
    points=[];missing=[]
    for block_id in spec['block_ids']:
        entry=blocks.get((spec['cell_key'],block_id))
        pair=None if entry is None else entry['pairs'].get(hypothesis)
        if pair is None or pair['variants'] is None:
            missing.append(dict(block_id=block_id,reason='block_not_selected' if entry is None else
                entry['status'] if pair is None else pair['null_reason']))
        else: points.append(dict(block_id=block_id,**pair))
    summaries=None;reason='batch_structure_invalid' if structural_failure else 'incomplete_nominal_blocks' if missing else None
    if reason is None:
        require(len(points)==spec['nominal_n'],'nominal sample count differs')
        summaries={variant:contrast_summary(hypothesis,[p['variants'][variant] for p in points],resamples=resamples,seed=seed)
            for variant in variants}
    required=None;boundary_sensitive=None;all_boundaries=None
    if summaries is not None:
        required_names=('nominal',) if hypothesis=='H2' else ('nominal','nominal_quantization')
        rules=[summaries[name]['numeric_rule_satisfied'] for name in required_names]
        required=None if any(value is None for value in rules) else all(rules)
        if hypothesis!='H2':
            rules=[summaries[name]['numeric_rule_satisfied'] for name in variants]
            if all(value is not None for value in rules):
                all_boundaries=all(rules)
                boundary_sensitive=any(summaries[name+suffix]['numeric_rule_satisfied']!=summaries['nominal'+suffix]['numeric_rule_satisfied']
                    for name in ('conditional_left','conditional_right') for suffix in ('','_quantization'))
    return dict(**spec,available_n=len(points),missing_blocks=missing,blocks=points,variants=summaries,
        summary_null_reason=reason,required_numeric_rule_satisfied=required,boundary_sensitive=boundary_sensitive,
        all_boundary_numeric_rules_satisfied=all_boundaries,scientific_conclusion=None,
        scientific_null_reason='source_precision_protocol_prerequisites_unverified')


def analyze_batches(inputs,*,max_events_per_batch=200000,max_files_per_batch=10000,max_bytes_per_batch=1<<30,
                    max_total_bytes=16<<30,resamples=10000,seed=91001):
    """inputs: 1..128 raw descriptors with optional independent evidence paths.

    Only captured plans are supported. Scientific precision/freeze validation and
    immutable publication remain separate from these provenance checks.
    """
    require(type(max_events_per_batch) is int and 1<=max_events_per_batch<=10000000,'invalid event bound')
    limits(max_files_per_batch,max_bytes_per_batch);limits(1,max_total_bytes)
    require(type(resamples) is int and 1<=resamples<=10000 and type(seed) is int and 0<=seed<=2**64-1,'invalid bootstrap options')
    descriptors=[];roots=[]
    for item in inputs:
        require(len(descriptors)<128 and isinstance(item,dict) and {'root'}<=item.keys()<=({'root'}|OPTIONS),'invalid batch input')
        root=Path(item['root']).absolute();resolved=root.resolve()
        require(all(not (resolved==p or resolved.is_relative_to(p) or p.is_relative_to(resolved)) for p in roots),
            'duplicate/overlapping batch roots')
        roots.append(resolved);descriptors.append(dict(item,root=root))
    require(descriptors,'empty batch inputs')
    descriptors=preflight(descriptors)
    snapshots=[];batches=[];selections={};plan=None;plan_sha=None;templates={};batch_ids=set();run_ids=set();projects=set();total=0;structural_failure=False
    for descriptor in descriptors:
        root=descriptor['root'];options={name:descriptor[name] for name in OPTIONS if name in descriptor}
        before=inventory(root,max_files=max_files_per_batch,max_bytes=max_bytes_per_batch,verify_receipts=False)
        total+=before['total_bytes'];require(total<=max_total_bytes,'aggregate analysis byte bound')
        audit=verify_batch(root,**options,max_events=max_events_per_batch,max_files=max_files_per_batch,max_bytes=max_bytes_per_batch)
        snapshots.append((root,before,audit,options))
        require(audit.get('input_inventory_sha256')==hashlib.sha256(index_bytes(before)).hexdigest(),'batch changed at verification')
        require(audit['batch_id'] is None or audit['batch_id'] not in batch_ids,'duplicate batch identity')
        if audit['batch_id'] is not None: batch_ids.add(audit['batch_id'])
        require(not (run_ids & audit['runs'].keys()),'duplicate run identity across batches')
        run_ids.update(audit['runs'])
        owned_projects={run['project'] for run in audit['runs'].values()}
        require(not (projects & owned_projects),'duplicate project identity across batches')
        projects.update(owned_projects)
        result=dict(input_root=str(root),batch_id=audit['batch_id'],audit=audit,blocks=[],run_calculations={})
        batches.append(result)
        states=[audit['gates'][name]['status'] for name in STRUCTURE]
        ready=all(value=='pass' for value in states) and not any(audit['gates'][name]['status']=='fail' for name in PROOF_GATES)
        if not ready: structural_failure=True
        hashes={entry['path']:entry['sha256'] for entry in before['files']}
        reader=BatchReader(root,hashes,max_events_per_batch)
        if not all(audit['gates'][name]['status']=='pass' for name in ('schedule','canonical_plan_binding','prepared_inputs')):
            result['status']='canonical_inputs_unavailable';continue
        captured=parse_document(plan_bytes_for_report(root,audit).decode('utf-8'))
        schedule=reader.document('batch-schedule.json')
        _expected(captured)
        if plan is None: plan=captured;plan_sha=audit['frozen_plan_sha256']
        require(captured==plan and audit['frozen_plan_sha256']==plan_sha,'mixed frozen plans')
        for profile,digest in schedule['template_sha256'].items():
            require(profile not in templates or templates[profile]==digest,'mixed template configurations')
            templates[profile]=digest
        result['status']='metadata_consistent' if ready else 'batch_structure_invalid'
        for bi,group in enumerate(schedule['blocks']):
            key=(group['selection']['cell_key'],group['selection']['block'])
            require(key not in selections,'duplicate selected cell/block across batches')
            attempts=[a for a in audit['attempts'] if a['block_index']==bi]
            observed=[a for a in attempts if a['state']=='observed']
            require(len(observed)<=1,'multiple observed attempts')
            entry=dict(cell_key=key[0],block_id=key[1],batch_id=audit['batch_id'],candidate_attempt=None,
                status='batch_structure_invalid' if not ready else 'not_observed',pairs={},member_run_ids=[],descriptive_attempt_selected=False)
            selections[key]=entry;result['blocks'].append(entry)
            if not ready or not observed: continue
            attempt=observed[0];entry['candidate_attempt']=attempt['attempt']
            entry['member_run_ids']=[slot['run_id'] for slot in attempt['jobs']]
            failed=False;unavailable=False;members={}
            for slot in attempt['jobs']:
                run=slot['run_id'];bound=audit['runs'].get(run)
                if bound is None or bound['verification'] is None or bound.get('binding',{}).get('status')!='pass':
                    unavailable=True;continue
                original=bound['verification']
                if any(original['gates'][name]['status']=='fail' for name in CORE): failed=True;continue
                if any(original['gates'][name]['status']!='pass' for name in CORE): unavailable=True;continue
                calculation=analyze_run(root/'runs'/run,max_events=max_events_per_batch,
                    max_files=max_files_per_batch,max_bytes=max_bytes_per_batch,source_evidence=options.get('source_evidence'))
                require(calculation['verification']==original,'run verification differs within batch analysis')
                result['run_calculations'][run]=calculation
                failed=failed or calculation['status']=='quality_invalid'
                unavailable=unavailable or calculation['status']!='descriptive_calculated'
                canonical=bound['canonical_job']
                require(canonical is not None,'canonical job absent after metadata audit')
                members[(canonical['job']['algorithm'],canonical['job']['variant'])]=(canonical,calculation)
            entry['status']='quality_invalid' if failed else 'quality_unavailable' if unavailable else 'observed_descriptive'
            if failed or unavailable: continue
            entry['descriptive_attempt_selected']=True
            for hypothesis,scenario,comparator in [('H1','E05a',('p2c_dae','no_age')),
                ('H2','E01',('p2c_dae','no_age')),('H3','E05a',('p2c_peak_ewma','default'))]:
                if key[0]!='delay/'+scenario: continue
                treatment=members.get(('p2c_dae','default'));control=members.get(comparator)
                if treatment is None or control is None: continue
                a,b=treatment[0],control[0]
                if a['job']['series']!='S1' or b['job']['series']!='S1': continue
                pair=dict(metadata=None,variants=None,null_reason=None)
                entry['pairs'][hypothesis]=pair
                try:
                    pair['metadata']=_pair_metadata(hypothesis,a,b)
                    left=treatment[1]['primary'].get(hypothesis);right=control[1]['primary'].get(hypothesis)
                    require(left is not None and right is not None,'primary cell unavailable')
                    if left['variants'] is None or right['variants'] is None:
                        pair['null_reason']=left['null_reason'] or right['null_reason'];continue
                    expected=('nominal',) if hypothesis=='H2' else VARIANTS
                    require(set(left['variants'])==set(right['variants'])==set(expected),'incomplete paired sensitivity variants')
                    pair['variants']={name:paired_effects(key[1],left['variants'][name],right['variants'][name]) for name in expected}
                except (ValueError,KeyError,TypeError):
                    pair.update(variants=None,null_reason='primary_pair_metadata_or_cohort_invalid')
    preliminary=provenance(batches,{})
    structural_failure=structural_failure or preliminary['source_consistency']['status']=='fail'
    comparisons={} if plan is None else {hypothesis:_summarize(hypothesis,spec,selections,
        resamples=resamples,seed=seed,structural_failure=structural_failure) for hypothesis,spec in _expected(plan).items()}
    proof=provenance(batches,comparisons)
    secondary=calculate_secondary(batches,structural_failure=structural_failure,resamples=resamples,seed=seed)
    for root,before,audit,options in snapshots:
        guard_batch_evidence(root,audit,options,max_files=max_files_per_batch,max_bytes=max_bytes_per_batch)
    for root,before,_,_ in snapshots:
        require(inventory(root,max_files=max_files_per_batch,max_bytes=max_bytes_per_batch,verify_receipts=False)==before,
            'raw batch changed during analysis')
    return dict(schema_version=1,protocol_version=2,kind='observed_primary_batch_calculation',scope='descriptive_functional',
        research_results=False,h1_eligible=False,h2_eligible=False,h3_eligible=False,
        source_verified=proof['source']['status']==proof['source_consistency']['status']=='pass',provenance_gates=proof,
        precision_evidence_verified=False,pair_identity_verified=proof['pair_provenance']['status']=='pass',scientific_conclusion=None,
        scientific_null_reason='source_precision_protocol_prerequisites_unverified',
        scientific_blockers=sorted(['precision','fault_clock_accuracy','frozen_protocol','run_measurement_validity']+
            [name for name,state in proof.items() if state['status']!='pass']+
            (['primary_nominal_coverage'] if not comparisons or any(c['missing_blocks'] for c in comparisons.values()) else [])),
        frozen_plan_sha256=plan_sha,template_sha256=templates,input_bytes=total,
        batches=sorted(batches,key=lambda b:(b['batch_id'] or '',b['audit'].get('input_inventory_sha256',''))),comparisons=comparisons,
        comparison_null_reason='canonical_inputs_unavailable' if plan is None else None,secondary=secondary)
