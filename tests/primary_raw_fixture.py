"""Complete synthetic closed raw; no workloads, timings or accuracy are measured."""
import copy
import json

from tests.test_verify_run import run_fixture,fixture,resign
from scripts.verify_run import expected_work_class


def document(root,name,value):
    (root/name).write_text(json.dumps(value)+'\n',encoding='utf-8')


def rows(root,name,values):
    (root/name).write_text(''.join(json.dumps(v)+'\n' for v in values),encoding='utf-8')


def primary_raw(root,scenario='E01',resolution=None):
    run_fixture(root)
    if resolution is None:
        resolution=json.loads((root/'resolution.json').read_bytes())
        config=resolution['config'];load=resolution['load_plan']
        config['scenario']=scenario
        config['arrivals'].update(reference_capacity_rps=2,
            stages=[dict(duration_s=300,rate_rps=1,transition='hold')])
        if scenario=='E05a':
            config['events']=[dict(event_id=name,type='state',offset_s=offset,replica_ids=['replica-4'],
                state=dict(service_multiplier=multiplier,available=True,fail_probability=0))
                for name,offset,multiplier in [('degrade',60,5),('recover',180,1)]]
        load['stages']=[dict(duration_ms=300000,target_rate_rps=1)]
        resolution['measurement_end_offset_ms']=300000
    else:
        resolution=copy.deepcopy(resolution)
        config=resolution['config'];load=resolution['load_plan']
    sends=[];offset=0;rate=load['start_rate_rps']
    for stage in load['stages']:
        duration_ns=stage['duration_ms']*1000000
        if not duration_ns:
            rate=stage['target_rate_rps'];continue
        assert rate==stage['target_rate_rps'] and duration_ns%1000000000==0
        sends.extend(offset+i*1000000000//rate for i in range(rate*(duration_ns//1000000000)))
        offset+=duration_ns
    run=load['run_id'];start=resolution['measurement_start_offset_ms']*1000000
    end=resolution['measurement_end_offset_ms']*1000000
    anchor=dict(schema_version=1,protocol_version=2,kind='producer_anchor',run_id=run,scenario='work',
        iteration_index=0,scenario_start_unix_ms=1010,observed_unix_ms=1011,
        clock_probes=[dict(probe_id=f'p{i}',sent_unix_ms=1000+i*2,received_unix_ms=1002+i*2) for i in range(3)])
    origin='2026-10-10T00:01:30.0095Z' if start else '2026-10-10T00:00:00.0095Z'
    binding=dict(schema_version=1,protocol_version=2,kind='producer_clock_binding',producer=anchor,
        host_probes=[dict(probe_id=f'p{i}',sent_unix_ms=1000+i*2,received_offset_ns=i*2000000,
                         sending_offset_ns=i*2000000+1000000) for i in range(3)],
        host_launch_utc='2026-10-10T00:00:00Z',host_receipt_utc='2026-10-10T00:00:01Z',
        host_receipt_offset_ns=1000000000,estimated_scenario_origin_utc='2026-10-10T00:00:00.0095Z',
        estimated_measurement_origin_utc=origin,warmup_ns=start,conditional_lower_ns=7000000,
        conditional_upper_ns=12000000,conditional_interval_width_ns=5000000,clock_error_bound_ns=None,
        h1_eligible=False,h2_eligible=False)
    base_clients,base_router,physical=fixture();clients=[];routers=[];terminals=[]
    count=len(sends)
    for i,send in enumerate(sends):
        work_class=expected_work_class(load['workload_seed'],i,load['long_fraction'])
        service=config['workload']['long_ms' if work_class=='long' else 'short_ms']
        duration=int((service+1)*1000000)
        if config['scenario'] in ('E01','E05a') and send==start+60000000000: duration=100000000
        request=f'{run}:{i}'
        clients.append(base_clients[0]|dict(run_id=run,request_id=request,work_index=i,send_offset_ns=send,
            terminal_offset_ns=send+duration,duration_ns=duration,full_call_duration_ns=duration,work_class=work_class,
            native_http_duration_ms=service+.123456,native_http_duration_ns=int(service*1000000)+123456))
        routers.append(base_router[0]|dict(run_id=run,request_id=request,token_id=i,
            reserve_offset_ns=send+1,terminal_offset_ns=send+3))
        terminals.append(physical['replica-1'][1]|dict(run_id=run,request_id=request,terminal_sequence=i+1,
            admit_offset_ns=send+1,start_offset_ns=send+2,end_offset_ns=send+3,work_class=work_class))
    rows(root,'client-events.jsonl',clients);rows(root,'router.stdout',routers)
    for endpoint in config['replicas']['endpoints']:
        replica=endpoint['id'];events=terminals if replica=='replica-1' else []
        boot=physical['replica-1'][0]|dict(run_id=run,replica_id=replica)
        shutdown=boot|dict(phase='shutdown',offset_ns=end+4,terminal_count=len(events))
        rows(root,replica+'.stdout',[boot,*events,shutdown])
    initial=config.get('initial_states',[dict(replica_id=e['id'],state=dict(service_multiplier=1,
        available=True,fail_probability=0)) for e in config['replicas']['endpoints']])
    timeline=[]
    def applied(phase,event_id,target,offset,state,action='state'):
        return dict(schema_version=1,protocol_version=2,run_id=run,event_id=event_id,target=target,phase=phase,
            action=action,origin_utc=origin,planned_offset_ns=offset,attempted=True,
            sent_utc='2026-10-10T00:00:01Z',ack_utc='2026-10-10T00:00:01.003Z',state=state,
            outcome='applied',actual_lower_offset_ns=offset+1000000,actual_upper_offset_ns=offset+3000000,
            anchor_uncertainty_ns=None,reported_applied_utc='2026-10-10T01:00:00Z' if action=='state' else None,
            reported_replica_offset_ns=5 if action=='state' else None,failure_reason=None)
    for i,state in enumerate(initial):
        timeline.append(applied('initialization',f'init-state-{i}',state['replica_id'],0,state['state']))
    for event in config['events']:
        for target in event['replica_ids']:
            timeline.append(applied('measurement',event['event_id'],target,round(event['offset_s']*1e9),event['state'],event['type']))
    rows(root,'timeline.jsonl',timeline)
    summary=dict(schema_version=1,protocol_version=2,run_id=run,planned=count,actual=count,terminal=count,
        dropped_iterations=0,iterations=count,preallocated_vus=load['preallocated_vus'],max_vus=load['max_vus'],
        achieved_rate_rps=count*1000000000/end,k6_version='2.3.0')
    (root/'k6.stdout').write_text('ARR_ANCHOR '+json.dumps(anchor)+'\n'+
        ''.join('ARR_EVENT '+json.dumps(v)+'\n' for v in clients)+'ARR_SUMMARY '+json.dumps(summary)+'\n',encoding='utf-8')
    receipt=json.loads((root/'execution-receipt.json').read_bytes())
    receipt.update(run_id=run,client_events=count,estimated_measurement_origin_utc=origin,
        measurement_duration_ms=resolution['measurement_end_offset_ms']-resolution['measurement_start_offset_ms'])
    for name,value in [('resolution.json',resolution),('resolved-config.json',config),('load-plan.json',load),
        ('producer-anchor.json',anchor),('producer-binding.json',binding),('generator-summary.json',summary),
        ('execution-receipt.json',receipt)]: document(root,name,value)
    resign(root)
