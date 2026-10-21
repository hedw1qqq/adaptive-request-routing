"""Analysis provenance boundaries; never precision, freeze or scientific approval."""
from pathlib import Path

from scripts.batch_verification import registration_guard_for_report
from scripts.compiler_provenance import validate_compiler_options,compiler_guard_for_report
from scripts.source_binding import bind_source
from scripts.validate_contracts import require
from scripts.verify_run import gate

OPTIONS={'recorded_root','source_evidence','registration_evidence_root','compiler_evidence'}
PROOF_GATES=('compiler_reproduction','compiler_run_source_alignment','plan_provenance','registration_inputs','registration_reference_integrity')


def validate_source_options(evidence):
    require(evidence is None or isinstance(evidence,dict) and
        {'repo','build_root','binary_root','runner_root'}<=evidence.keys()<=
        {'repo','build_root','binary_root','runner_root','go'},'invalid source evidence options')
    if evidence is not None:
        if 'go' in evidence: require(isinstance(evidence['go'],str) and evidence['go'],'invalid source Go decoder')
        return dict(evidence,**{name:Path(evidence[name]).absolute() for name in ('repo','build_root','binary_root','runner_root')})
    return None


def preflight(descriptors):
    """Check the whole input set before any compiler writes, including later roots."""
    protected=[];outputs=[];normalized=[]
    for original in descriptors:
        item=dict(original)
        require(item.get('recorded_root') is None or isinstance(item['recorded_root'],str),'invalid recorded root option')
        protected.append(Path(item['root']).resolve())
        source=validate_source_options(item.get('source_evidence'))
        if source is not None: item['source_evidence']=source
        if source is not None: protected.extend(Path(source[k]).resolve() for k in ('build_root','binary_root','runner_root'))
        references=item.get('registration_evidence_root')
        if references is not None:
            item['registration_evidence_root']=Path(references).absolute();protected.append(Path(references).resolve())
        compiler=item.get('compiler_evidence');validate_compiler_options(compiler)
        if compiler is not None:
            if 'go' in compiler: require(isinstance(compiler['go'],str) and compiler['go'],'invalid compiler Go')
            compiler=dict(compiler,**{name:Path(compiler[name]).absolute() for name in ('repo','build_root','runner_root','output')})
            item['compiler_evidence']=compiler
            protected.extend(Path(compiler[k]).resolve() for k in ('build_root','runner_root'))
            output=Path(compiler['output']).absolute()
            require(not output.exists() and not output.is_symlink() and output.parent.is_dir(),'compiler capture must be fresh with existing parent')
            outputs.append(output.resolve())
        normalized.append(item)
    for i,output in enumerate(outputs):
        require(all(not output.is_relative_to(root) and not root.is_relative_to(output) for root in protected),
            'compiler output overlaps analysis inputs/evidence')
        require(all(not output.is_relative_to(other) and not other.is_relative_to(output) for other in outputs[:i]),
            'compiler outputs overlap')
    return normalized


def guard_run_source(root,report,evidence):
    if evidence is None or report['gates']['source']['status']!='pass': return
    previous=report['observations'].get('source_binding',{})
    require(previous.get('status')=='pass' and previous.get('source_verified') is True,'unbound source PASS')
    current=bind_source(run_root=root,**evidence)
    require(current==previous and current['status']=='pass','source evidence changed during analysis')


def guard_batch_evidence(root,report,options,*,max_files,max_bytes):
    registration_guard_for_report(root,report,options.get('registration_evidence_root'),max_files=max_files,max_bytes=max_bytes)
    compiler_guard_for_report(report,options.get('compiler_evidence'))
    for run,item in report['runs'].items():
        if item['verification'] is not None:
            guard_run_source(Path(root)/'runs'/run,item['verification'],options.get('source_evidence'))


def _combine(values,empty_reason):
    if not values: return gate('unknown',empty_reason)
    status='fail' if any(v['status']=='fail' for v in values) else 'unknown' if any(v['status']!='pass' for v in values) else 'pass'
    return gate(status,*sorted({reason for v in values if v['status']!='pass' for reason in v['reasons']}))


def provenance(batches,comparisons):
    audits=[b['audit'] for b in batches]
    result={name:_combine([a['gates'][name] for a in audits],'no_batch_proof') for name in PROOF_GATES}
    sources=[];commits=set()
    for audit in audits:
        for item in audit['runs'].values():
            report=item['verification']
            state=gate('unknown','run_verification_unavailable') if report is None else report['gates']['source']
            if state['status']=='pass':
                bound=report['observations'].get('source_binding',{})
                if bound.get('status')!='pass' or bound.get('source_verified') is not True or not bound.get('commit'):
                    state=gate('fail','source_observation_not_bound')
                else: commits.add(bound['commit'])
            sources.append(state)
        if audit['gates']['compiler_reproduction']['status']=='pass':
            commits.add(audit['compiler_reproduction_observation']['compiler_fingerprint']['commit'])
    result['source']=_combine(sources,'no_retained_runs')
    result['source_consistency']=gate('fail','mixed_committed_sources') if len(commits)>1 else \
        gate('pass') if commits and result['source']['status']=='pass' else gate('unknown','run_source_not_fully_verified')
    exclusions=any(a['state']=='external_invalid' for audit in audits for a in audit['attempts'])
    result['external_exclusion_evidence']=gate('unknown','external_exclusion_requires_independent_evidence') if exclusions else gate('pass')
    chain=[result[name] for name in ('source','source_consistency','compiler_reproduction','compiler_run_source_alignment',
        'plan_provenance','registration_reference_integrity','external_exclusion_evidence')]
    result['pair_provenance']=_combine(chain,'no_pair_provenance')
    if result['pair_provenance']['status']=='pass' and not any(c['blocks'] for c in comparisons.values()):
        result['pair_provenance']=gate('unknown','no_observed_primary_pairs')
    return result
