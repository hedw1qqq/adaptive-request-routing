"""Explicit direct-only clock source identity/stream checks; no host binding."""
import hashlib
from pathlib import Path

from scripts import compose_functional as cf
from scripts.artifact_retention import source_file
from scripts.validate_contracts import load_document,validate_document

CLOCK_SOURCE='k6_go_monotonic_spike_v1'
PIN='e0887846143ab176d4b5483c9d52cf3b3e009f1a'


def binary_hash(path):
    h=hashlib.sha256();size=0
    with source_file(path) as stream:
        first=stream.read(4);cf.require(first==b'\x7fELF','monotonic producer is not Linux ELF');h.update(first);size=4
        while chunk:=stream.read(65536):
            size+=len(chunk);cf.require(size<=128<<20,'monotonic executable exceeds bound');h.update(chunk)
    return size,h.hexdigest()


def descriptor(path):
    path=Path(path).absolute();meta=path.parent/'report.json'
    with source_file(meta) as stream:raw=stream.read(65537)
    cf.require(len(raw)<=65536,'SDK descriptor exceeds bound');value=load_document(raw.decode('utf-8'))
    cf.require(value.get('kind')=='k6_monotonic_module_feasibility' and value.get('schema_version')==1 and
        value.get('status')=='feasibility_observed' and value.get('cleanup_verified') is True and
        value.get('base_k6_commit')==PIN and value.get('stock_release_archive') is False and
        value.get('go_version')=='go version go1.27.2 linux/amd64','unsupported SDK build descriptor')
    for key in ('native','docker'):
        fixture=value.get(key)
        cf.require(isinstance(fixture,dict) and fixture.get('vus')==4 and fixture.get('readings')==4000 and
            fixture.get('common_epoch_verified') is True and fixture.get('scenario_start_has_monotonic') is True,
            'SDK module fixture not completed')
    version=value.get('reported_version')
    cf.require(isinstance(version,str) and 0<len(version)<=4096 and 'k6/x/arrclock_spike [js]' in version,'missing custom executable identity')
    size,sha=binary_hash(path);cf.require(sha==value.get('custom_binary_sha256'),'SDK executable/descriptor SHA mismatch')
    return dict(kind='custom_monotonic_k6_reference',clock_source=CLOCK_SOURCE,path=str(path),bytes=size,sha256=sha,
        descriptor_path=str(meta),descriptor_sha256=hashlib.sha256(raw).hexdigest(),reported_version=version,
        base_k6_commit=PIN,go_version=value['go_version'],source_verified=False)


def recheck(reference):
    cf.require(descriptor(reference['path'])==reference,'monotonic producer reference changed')


def generator_override(reference):
    return dict(entrypoint=['/arr-k6'],environment={'ARR_MONOTONIC_DIRECT':'1'},
        volumes=[dict(type='bind',source=reference['path'],target='/arr-k6',read_only=True)],
        command=['run','--quiet','--no-usage-report','--new-machine-readable-summary=false',
            '--log-format=json','--log-output=stdout','/work/load/monotonic-workload.mjs'])


def parse_stream(raw,*,bound=False):
    cf.require(type(bound) is bool,'invalid monotonic stream mode')
    anchor_prefix='ARR_MONO_BOUND_ANCHOR ' if bound else 'ARR_MONO_ANCHOR '
    anchor_schema='producer-monotonic-bound-anchor' if bound else 'producer-monotonic-anchor'
    anchor=summary=None;clients=[]
    for line in raw.decode('utf-8').splitlines():
        if line.startswith('{'):
            record=load_document(line)
            cf.require(isinstance(record,dict) and isinstance(record.get('msg'),str),'malformed producer log record')
            cf.require(record.get('level') not in ('error','fatal','panic'),'monotonic producer observation failure')
            message=record.get('msg','')
            if message.startswith('ARR_'):cf.require(record.get('source')=='console','non-console producer record')
        else:message=line
        if message.startswith(anchor_prefix):
            cf.require(anchor is None and summary is None and not clients,'duplicate/late monotonic anchor')
            anchor=load_document(message[len(anchor_prefix):]);validate_document(anchor_schema,anchor)
            cf.require(anchor['observed_ns']>=anchor['scenario_start_ns'],'backwards monotonic anchor')
        elif message.startswith('ARR_EVENT '):
            cf.require(anchor is not None and summary is None,'client outside monotonic source stream')
            row=load_document(message[len('ARR_EVENT '):]);validate_document('client-event',row)
            cf.require(row['run_id']==anchor['run_id'],'foreign monotonic client');clients.append(row)
        elif message.startswith('ARR_MONO_SUMMARY '):
            cf.require(anchor is not None and summary is None,'missing anchor/duplicate monotonic summary')
            summary=load_document(message[len('ARR_MONO_SUMMARY '):]);validate_document('monotonic-generator-summary',summary)
        elif message.startswith('ARR_'):raise ValueError('legacy/unknown marker in monotonic stream')
    cf.require(anchor is not None and summary is not None,'missing monotonic source/summary')
    cf.require(all(summary[k]==anchor[k] for k in ('run_id','epoch_id','clock_source','clock_module','go_version')),'monotonic summary source mismatch')
    cf.require(summary['actual']==summary['terminal']==summary['iterations']==len(clients),'unclosed monotonic client accounting')
    cf.require(len({row['request_id'] for row in clients})==len(clients),'duplicate monotonic client')
    return clients,summary,anchor
