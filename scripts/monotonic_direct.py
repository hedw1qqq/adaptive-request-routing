"""Explicit direct-only clock source identity/stream checks; no host binding."""

from scripts import compose_functional as cf
from scripts.validate_contracts import load_document,validate_document

from scripts.monotonic_reference import CLOCK_SOURCE, PIN, binary_hash, descriptor, recheck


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
