"""Hash-bound scenario/clock adapter for retrospective stabilization diagnostics."""
from analysis.transitions import _Series,_ns
from scripts.validate_contracts import require

NS=1000000000
SCENARIOS={'E03','E05a','E05b','E06b','E07','E11','E11b'}


def _spec(config,start,end):
    scenario=config['scenario'];events=config['events']
    require(config['observations']['slo_ms']==100 and config['observations']['adaptation_window_s']==10,
        'noncanonical transition observation settings')
    require(end-start==(360 if scenario=='E07' else 300)*NS,'noncanonical transition duration')
    if scenario=='E03':
        stages=config['arrivals']['stages']
        require(not events and [s['duration_s'] for s in stages]==[60,30,210] and
            all(s.get('transition','hold')=='hold' for s in stages) and stages[0]['rate_rps']==stages[2]['rate_rps'] and
            stages[1]['rate_rps']>stages[0]['rate_rps'],'noncanonical E03 load restoration')
        return [('load_restored',None,(240,300))]
    if scenario=='E07':
        expected=[(120,'state',1,{'replica-4'})];spec=[('recovered',0,(300,360))]
        initial={s['replica_id']:s['state'] for s in config.get('initial_states',[])}
        require(initial.get('replica-4')==dict(service_multiplier=5,available=True,fail_probability=0),'missing E07 initial slowdown')
    elif scenario=='E06b':
        expected=[(60,'stop',None,{'replica-4'}),(120,'start',None,{'replica-4'})]
        spec=[('down',0,(90,120)),('restored',1,(240,300))]
    else:
        ids={'replica-3','replica-4'} if scenario=='E05b' else {'replica-4'}
        expected=[(60,'state',5,ids),(180,'state',1,ids)]
        spec=[('degraded',0,(120,180)),('recovered',1,(240,300))]
    require(len(events)==len(expected),'wrong transition event count')
    for event,(offset,action,multiplier,targets) in zip(events,expected):
        require(event['offset_s']==offset and event['type']==action and set(event['replica_ids'])==targets,
            'noncanonical transition event')
        state=None if multiplier is None else dict(service_multiplier=multiplier,available=True,fail_probability=0)
        require(event['state']==state,'noncanonical transition state')
    return spec


def _project(config,binding,timeline,run_id,start,end):
    require(binding['producer']['run_id']==run_id and type(binding['warmup_ns']) is int and binding['warmup_ns']==start,
        'transition binding identity/warmup differs')
    lower=binding['conditional_lower_ns'];upper=binding['conditional_upper_ns']
    require(_ns(lower) and _ns(upper) and lower<=upper,'invalid transition clock bounds')
    mid=lower+(upper-lower)//2;points=[]
    for event in config['events']:
        rows=[]
        for target in event['replica_ids']:
            matched=[r for r in timeline if r['phase']=='measurement' and r['event_id']==event['event_id'] and r['target']==target]
            require(len(matched)==1,'missing/duplicate applied transition target');row=matched[0]
            require(row['run_id']==run_id and row['attempted'] and row['outcome']=='applied' and
                row['origin_utc']==binding['estimated_measurement_origin_utc'] and row['action']==event['type'] and
                row['state']==event['state'] and row['planned_offset_ns']==event['offset_s']*NS and
                _ns(row['actual_lower_offset_ns']) and _ns(row['actual_upper_offset_ns']) and
                row['actual_lower_offset_ns']<=row['actual_upper_offset_ns'],'applied transition/config/binding mismatch')
            rows.append(row)
        a=min(r['actual_lower_offset_ns'] for r in rows);b=max(r['actual_upper_offset_ns'] for r in rows)
        projected=dict(nominal=start+(a+b)//2,conditional_left=start+a+mid-upper,conditional_right=start+b+mid-lower)
        require(start<=projected['conditional_left']<=projected['nominal']<=projected['conditional_right']<end,
            'projected transition outside measurement')
        points.append(dict(points=projected,applied_interval_width_ns=b-a,
            conditional_t0_width_ns=projected['conditional_right']-projected['conditional_left']))
    return points


def analyze_transitions(reader,config,clients,run_id,start,end,*,max_events):
    result=dict(scope='descriptive_functional',research_results=False,time_alignment_verified=False,
        absolute_clock_error_bound_ns=None,status='not_applicable',null_reason='not_a_transition_scenario',events=[])
    if config['scenario'] not in SCENARIOS: return result
    try: spec=_spec(config,start,end)
    except (ValueError,KeyError,TypeError):
        result.update(status='unavailable',null_reason='transition_config_not_canonical');return result
    projected=None
    if config['scenario']!='E03':
        if 'producer-binding.json' not in reader.hashes:
            result.update(status='unavailable',null_reason='clock_binding_unavailable');return result
        try:
            projected=_project(config,reader.document('producer-binding.json','producer-binding'),
                reader.rows('timeline.jsonl','timeline'),run_id,start,end)
        except (ValueError,KeyError,TypeError):
            result.update(status='unavailable',null_reason='transition_projection_invalid');return result
    routers=reader.rows('router.stdout','router-event')
    series=_Series(clients,routers,expected_run_id=run_id,replica_ids=[e['id'] for e in config['replicas']['endpoints']],max_events=max_events)
    for label,index,(ref_start,ref_end) in spec:
        event_id='load-restoration-90' if index is None else config['events'][index]['event_id']
        points=dict(nominal=start+90*NS) if index is None else projected[index]['points']
        variants={}
        for name,t0 in points.items():
            phase_end=end if index is None or index+1==len(projected) else projected[index+1]['points'][name]
            if phase_end<=t0:
                variants[name]=dict(status='unavailable',null_reason='invalid_phase_projection',adaptation_time_ns=None)
            else:
                variants[name]=series.calculate(t0_ns=t0,phase_end_ns=phase_end,
                    reference_start_ns=start+ref_start*NS,reference_end_ns=start+ref_end*NS)
        result['events'].append(dict(label=label,event_id=event_id,
            timing_basis='client_scheduled_load_boundary' if index is None else 'conditional_applied_control_envelope',
            timing=None if index is None else projected[index],variants=variants))
    result.update(status='calculated',null_reason=None)
    return result
