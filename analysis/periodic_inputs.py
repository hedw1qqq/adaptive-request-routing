"""Hash-bound canonical E08 adapter. Target rate is config input, not actual arrival proof."""
from analysis.periodic import periodic,NS
from scripts.validate_contracts import require


def analyze_periodic(reader,config,clients,run_id,start,end,*,max_events):
    result=dict(scope='descriptive_functional',research_results=False,status='not_applicable',
        null_reason='not_a_periodic_scenario',calculation=None)
    if config['scenario']!='E08': return result
    try:
        stages=config['arrivals']['stages'];rates=[s['rate_rps'] for s in stages]
        require(config['observations']['slo_ms']==100 and config['observations']['window_s']==5 and
            end-start==480*NS and not config['events'] and len(stages)==16 and
            all(s['duration_s']==30 and s.get('transition','hold')=='hold' for s in stages) and
            0<rates[0]<rates[1] and
            all(rate==rates[i%2] for i,rate in enumerate(rates)),'noncanonical periodic config')
    except (ValueError,KeyError,TypeError,IndexError):
        result.update(status='unavailable',null_reason='periodic_config_not_canonical');return result
    result['calculation']=periodic(clients,reader.rows('router.stdout','router-event'),expected_run_id=run_id,
        replica_ids=[e['id'] for e in config['replicas']['endpoints']],start_ns=start,end_ns=end,
        target_rates_rps=[rate for rate in rates for _ in range(6)],max_events=max_events)
    result.update(status='calculated',null_reason=None)
    return result
