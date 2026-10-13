"""Oracle for closed functional fixtures; a quality-invalid report remains invalid."""
from scripts.validate_contracts import require


def check_report(report):
    require(all(report[key] is False for key in ('research_results','h1_eligible','h2_eligible')), 'functional report claimed science')
    gates = report['gates']
    require(gates['integrity']['status']=='pass', 'fixture integrity failed')
    for name in ('source','runtime','precision','measurement_completion'):
        require(gates[name]['status']=='unknown', 'unverified fixture prerequisite promoted')
    if report['receipt_status']=='aborted':
        require(gates['execution']['status']=='fail', 'partial execution promoted')
        return 'aborted'
    require(report['receipt_status']=='completed', 'unexpected functional execution status')
    if 'generator_input' in gates:
        require(gates['generator_input']['status']=='pass' or
                gates['generator_input']==dict(status='unknown',reasons=['legacy_without_generator_capture']),
                'generator input contradiction')
    for name in ('execution','configuration','events','timeline','physical','clock_binding'):
        require(gates[name]['status']=='pass', 'functional observation contradiction')
    if gates['generator']['status']=='pass': return 'observed_consistent'
    counts = report['observations']['arrival_counts']
    require(gates['generator']==dict(status='fail',reasons=['arrival_accounting_or_drops']) and
            all(type(counts[k]) is int for k in ('planned','actual','dropped','gap')) and
            counts['dropped']>0 and counts['actual']>=0 and counts['planned']>=0 and abs(counts['gap'])<=1 and
            counts['planned']-counts['actual']-counts['dropped']==counts['gap'], 'unexpected generator quality failure')
    return 'quality_invalid_generator_drops'
