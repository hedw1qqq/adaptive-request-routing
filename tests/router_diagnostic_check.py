"""Actual Go Recorder DTOs plus synthetic client wrappers; no experimental results."""
import argparse
import hashlib
import json
from pathlib import Path

from analysis.router_diagnostics import router_diagnostics
from scripts.artifact_retention import source_file
from scripts.build_provenance import save_document
from scripts.validate_contracts import require
from tests.test_analysis_cohorts import event,MS

ROOT=Path(__file__).resolve().parents[1]


def check(source,output):
    source=Path(source).absolute();output=Path(output).absolute()
    require(not output.resolve().is_relative_to(source.resolve()) and not source.resolve().is_relative_to(output.resolve()),'checker output overlaps input')
    output.mkdir(mode=0o700,exist_ok=False)
    def payloads():
        require({p.name for p in source.iterdir()}=={'router.jsonl','traces.jsonl','health.jsonl'},'wrong fixture file set')
        result={}
        for name in ('router.jsonl','traces.jsonl','health.jsonl'):
            with source_file(source/name) as stream: value=stream.read((1<<20)+1)
            require(len(value)<=1<<20,'fixture byte bound');result[name]=value
        return result
    before=payloads()
    def rows(name): return [json.loads(row) for row in before[name].decode('utf-8').splitlines()]
    routers=rows('router.jsonl');traces=rows('traces.jsonl');health=rows('health.jsonl');clients=[]
    require(len(routers)==len(traces)==3 and len(health)==2,'wrong fixed Go recorder counts')
    for i,r in enumerate(routers):
        send=i*1000000000
        clients.append(event(i,send,10*MS)|dict(run_id='synthetic_router_diagnostics',request_id=r['request_id'],replica_id=r['replica_id']))
    config=json.loads((ROOT/'tests/fixtures/contracts/config-valid.json').read_bytes())
    config['variant']='no_age';config['policy']['beta']=0;config['observations'].update(seed=7,pair_trace_fraction=1)
    config['replicas']['endpoints']=[dict(id=i,url='http://'+i+':8080') for i in ('a','b')]
    result=router_diagnostics(clients,routers,health,traces,expected_run_id='synthetic_router_diagnostics',config=config,
        start_ns=0,end_ns=3000000000)
    require(result['measurement_age_counts']==dict(client_attempts=3,reservations=3,age_active=2,age_changes_winner=2) and
        result['sampled_traces']['records']==3 and result['all_run_first_age_change_router_offset_ns']==1020000000,'Go/Python age disagreement')
    require(result['health']['a']['recorded_down_up_intervals'][0]['recorded_down_up_duration_ns']==2000000000,
        'shared-recorder health interval differs')
    require(result['clock_translation']['status']=='conditional' and result['events'][0]['age']['delay_interval_ns']==
        dict(lower=999000000,upper=1011000000) and not result['time_alignment_verified'],'conditional clock falsely verified')
    require(payloads()==before,'Go fixture changed')
    save_document(output/'calculation.json',dict(fixture_kind='synthetic_test_fixture',**result))
    summary=dict(go_router_receipts=3,go_sampled_traces=3,go_health_events=2,age_changes=2,
        first_router_offset_ns=1020000000,recorded_down_up_ns=2000000000,raw_unchanged=True,research_results=False,
        source_sha256={k:hashlib.sha256(v).hexdigest() for k,v in before.items()})
    save_document(output/'summary.json',summary);print(json.dumps(summary,sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--input',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.input,args.output)
