"""Exact prepared metadata validation; independent compiler/pilot proof is separate."""
import hashlib
from scripts.validate_contracts import require,validate_document
from scripts.verify_run import parse_document,gate


def inspect_prepared_inputs(document,schedule):
    validate_document('batch-inputs',document)
    plan_raw=document['plan_json'].encode('utf-8')
    require(len(plan_raw)<=8<<20,'captured plan byte bound')
    plan=parse_document(document['plan_json'])
    require(isinstance(plan,dict) and all(plan.get(key)==value for key,value in schedule['plan'].items()),'captured plan binding mismatch')
    require(set(document['templates'])==set(schedule['template_sha256']),'captured template profiles differ')
    templates={}
    for profile,raw in document['templates'].items():
        require(len(raw.encode('utf-8'))<=1<<20 and hashlib.sha256(raw.encode('utf-8')).hexdigest()==schedule['template_sha256'][profile],
                'captured template hash mismatch')
        config=parse_document(raw);validate_document('config',config)
        require(config['workload']['profile']==profile,'captured template workload profile differs')
        templates[profile]=config
    registration=document['registration']
    if plan['kind']=='protocol2_budget_plan':
        require(registration is None and plan['registration_sha256']=='' and plan['e09_source'] is None,'budget registration fabricated')
        registration_gate=gate('unknown','budget_plan_without_registration')
    else:
        require(plan['kind']=='protocol2_registered_plan' and registration is not None,'registered inputs missing')
        raw=registration['registration_json'].encode('utf-8')
        require(len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==plan['registration_sha256'],'registration exact bytes/hash mismatch')
        config=parse_document(registration['registration_json']);validate_document('plan-registration',config)
        require(all(config[key]==plan[key] for key in ('primary_blocks','warmup_seconds','drain_seconds','cooldown_seconds',
                'schedule_order_seed','e09_rates','e09_source')),'registration parameters differ from plan')
        pilot_raw=registration['pilot_selection_json']
        if plan['e09_source'] is None:
            require(pilot_raw is None,'unexpected pilot metadata')
            registration_gate=gate('pass')
        else:
            require(pilot_raw is not None and len(pilot_raw.encode('utf-8'))<=65536 and
                hashlib.sha256(pilot_raw.encode('utf-8')).hexdigest()==plan['e09_source']['sha256'],'pilot selection exact bytes/hash mismatch')
            selection=parse_document(pilot_raw);validate_document('e09-pilot-selection',selection)
            require(selection['pilot_block_ids']==[1001,1002,1003] and selection['e09_rates']==plan['e09_rates'],'pilot selection parameters mismatch')
            registration_gate=gate('unknown','referenced_pilot_raw_requires_independent_revalidation')
    return plan_raw,templates,registration_gate


def check_common_template(config,template):
    for key in ('replicas','router','deadlines','health','resources'):
        require(config[key]==template[key],'resolved common template component differs')
    for key in ('reference_capacity_rps','preallocated_vus','max_vus'):
        require(config['arrivals'][key]==template['arrivals'][key],'resolved common arrival setting differs')
    require({k:v for k,v in config['observations'].items() if k!='seed'}==
            {k:v for k,v in template['observations'].items() if k!='seed'},'resolved common observer setting differs')
