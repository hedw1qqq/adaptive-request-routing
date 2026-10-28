"""Fresh replay of retained auxiliary four-target observations; no accuracy claim."""
import argparse
from argparse import Namespace
import hashlib
import json
from pathlib import Path
import subprocess

from scripts import calibration_equal as ce
from scripts.monotonic_direct import parse_stream,recheck
from scripts.validate_contracts import validate_document
from scripts.verify_run import expected_work_class


def check_schedule(plan,inputs):
    """Independent auxiliary plan reconstruction; no producer builder calls."""
    rate,seconds,warmup=inputs['rate'],inputs['seconds'],inputs['warmup']
    connection=inputs.get('connection_rate')
    assert type(rate) is int and 1<=rate<=4000 and type(seconds) is int and 10<=seconds<=120
    assert type(warmup) is int and 0<=warmup<=(90 if connection is None else 110)
    if connection is None:
        start,budget=rate,100000
        expected=[dict(duration_ms=(warmup+seconds)*1000,target_rate_rps=rate)]
    else:
        assert type(connection) is int and 1<=connection<=rate and warmup>=30
        start,budget=connection,200000
        expected=[dict(duration_ms=30000,target_rate_rps=connection)]
        if connection!=rate:expected.append(dict(duration_ms=0,target_rate_rps=rate))
        expected.append(dict(duration_ms=(warmup-30+seconds)*1000,target_rate_rps=rate))
    assert sum(s['duration_ms']*s['target_rate_rps'] for s in expected)<=budget*1000
    assert plan['start_rate_rps']==start and plan['stages']==expected


def check(root):
    root=Path(root)
    def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    guard={}
    for line in (root/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1)
        assert Path(name).name==name and name not in guard and sha(root/name)==expected
        guard[name]=expected
    def read(name):return json.loads((root/name).read_text('utf-8'))
    inputs=read('inputs.json');report=read('report.json');clients,summary,anchor=parse_stream((root/'k6.stdout').read_bytes())
    budget=inputs.get('artifact_budget_mib',256)
    assert type(budget) is int and budget in (256,512)
    manifest=read('manifest.json')
    assert manifest.get('max_payload_bytes',256<<20)==budget*(1<<20) and manifest['total_bytes']<=budget*(1<<20)
    assert report['kind']=='equal_direct_calibration_observation' and inputs['equal_direct'] is True
    assert report['status']=='observed' and report['cleanup_verified'] and report['quality_verified']
    assert read('equal-targets.json')==ce.targets()
    plan=read('load-plan.json');validate_document('load-plan',plan)
    assert plan['run_id']==report['run_id'] and plan['index_offset']==0 and plan['workload_seed']==str(inputs['seed'])
    assert plan['preallocated_vus']==plan['max_vus']==inputs['vus']
    check_schedule(plan,inputs)
    assert all(row['work_class']==expected_work_class(plan['workload_seed'],row['work_index'],plan['long_fraction']) for row in clients)
    assert anchor==read('producer-monotonic-origin.json') and summary==read('generator-summary.json')
    assert clients==[json.loads(s) for s in (root/'client-events.jsonl').read_text('utf-8').splitlines()]
    streams={r:[json.loads(s) for s in (root/(r+'.stdout')).read_text('utf-8').splitlines() if s.strip()] for r in ce.REPLICAS}
    fresh=ce.equal_summary(clients,streams,summary,run_id=report['run_id'],warmup=inputs['warmup'],seconds=inputs['seconds'])
    assert all(report[k]==v for k,v in fresh.items())
    assert not report['source_verified'] and not report['precision_verified'] and not report['research_results']
    assert report['native_error_bound_ns'] is None and report['provisional_C_ref_rps'] is None
    source=read('adapter-sources.json');assert [e['path'] for e in source['files']]==list(ce.SOURCES)
    for entry in source['files']:assert sha(root/entry['snapshot'])==entry['sha256']
    for name,has_generator in [('settings-before.json',False),('settings-after.json',True)]:
        projected=read(name)
        containers=[dict(Config=dict(Labels=row['labels'],Env=row['gomaxprocs']),HostConfig=row['host_config']) for row in projected]
        ce.verify_settings(containers,Namespace(**inputs),generator=has_generator)
    recheck(report['producer_reference'])
    environment=read('environment.json')
    assert subprocess.check_output(['docker','info','--format','{{.ID}}'],timeout=15).decode().strip()==environment['ID']
    project=read('owner.json')['project']
    for command in [['docker','ps','-aq','--filter','label=com.docker.compose.project='+project],
        ['docker','network','ls','-q','--filter','label=com.docker.compose.project='+project]]:
        assert not subprocess.check_output(command,timeout=15).strip()
    assert all(sha(root/name)==expected for name,expected in guard.items())
    print(json.dumps(dict(run_id=report['run_id'],actual=summary['actual'],dropped=summary['dropped_iterations'],
        per_target={r:fresh['per_target'][r]['actual_count'] for r in ce.REPLICAS},audit='PASS',research_results=False)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',required=True,type=Path)
    check(p.parse_args().input)
