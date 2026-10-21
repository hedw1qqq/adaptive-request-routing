"""Oracle for closed functional fixtures; a quality-invalid report remains invalid."""
from scripts.validate_contracts import require


def check_report(report,expected_source='unknown'):
    require(all(report[key] is False for key in ('research_results','h1_eligible','h2_eligible')), 'functional report claimed science')
    gates = report['gates']
    require(gates['integrity']['status']=='pass', 'fixture integrity failed')
    require(expected_source in ('unknown','pass') and gates['source']['status']==expected_source,'unexpected source prerequisite')
    if expected_source=='pass':
        binding=report['observations']['source_binding']
        require(binding['kind']=='owned_run_source_binding' and binding['status']=='pass' and binding['scope']=='app_generator_runner' and
                binding['source_verified'] is True and binding['run_inventory_sha256']==report['input_inventory_sha256'],'unbound source promotion')
    for name in ('runtime','precision','measurement_completion'):
        require(gates[name]['status']=='unknown', 'unverified fixture prerequisite promoted')
    if 'environment' in gates:
        environment = gates['environment']
        require(environment['status'] in ('pass', 'unknown'), 'environment capture contradiction')
        if environment != dict(status='unknown', reasons=['legacy_without_environment_capture']):
            observation = report['observations']['environment']
            require(observation['kind']=='engine_runner_environment_audit' and observation['scope']=='engine_runner_environment_consistency' and
                    all(observation[k] is False for k in ('runtime_verified','resource_verified','research_results')), 'environment promoted global proof')
    if 'app_runtime_collection' in gates:
        app = gates['app_runtime_collection']
        require(app['status'] in ('pass', 'unknown'), 'app runtime collection contradiction')
        if app != dict(status='unknown', reasons=['legacy_without_app_runtime_capture']):
            observation = report['observations']['app_runtime_collection']
            require(observation['kind']=='owned_app_runtime_collection_audit' and observation['scope']=='app_stream_consistency' and
                    observation['runtime_verified'] is False and observation['resource_verified'] is False and
                    observation['research_results'] is False, 'app collection promoted global proof')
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
    return classify_generator(report)


def classify_generator(report):
    """Only the known drop-quality failure may become a diagnostic outcome."""
    gates=report['gates']
    if gates['generator']['status']=='pass': return 'observed_consistent'
    counts = report['observations']['arrival_counts']
    require(gates['generator']==dict(status='fail',reasons=['arrival_accounting_or_drops']) and
            all(type(counts[k]) is int for k in ('planned','actual','dropped','gap')) and
            counts['dropped']>0 and counts['actual']>=0 and counts['planned']>=0 and abs(counts['gap'])<=1 and
            counts['planned']-counts['actual']-counts['dropped']==counts['gap'], 'unexpected generator quality failure')
    return 'quality_invalid_generator_drops'
