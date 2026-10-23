"""Stdlib-only explicit SDK descriptor identity; never a precision claim."""
import hashlib
from pathlib import Path

from scripts.artifact_retention import source_file, require, load_document

CLOCK_SOURCE='k6_go_monotonic_spike_v1'
PIN='e0887846143ab176d4b5483c9d52cf3b3e009f1a'


def binary_hash(path):
    h=hashlib.sha256();size=0
    with source_file(path) as stream:
        first=stream.read(4);require(first==b'\x7fELF','monotonic producer is not Linux ELF');h.update(first);size=4
        while chunk:=stream.read(65536):
            size+=len(chunk);require(size<=128<<20,'monotonic executable exceeds bound');h.update(chunk)
    return size,h.hexdigest()


def descriptor(path):
    path=Path(path).absolute();meta=path.parent/'report.json'
    with source_file(meta) as stream:raw=stream.read(65537)
    require(len(raw)<=65536,'SDK descriptor exceeds bound');value=load_document(raw.decode('utf-8'))
    require(isinstance(value,dict) and value.get('kind')=='k6_monotonic_module_feasibility' and
        type(value.get('schema_version')) is int and value['schema_version']==1 and
        value.get('status')=='feasibility_observed' and value.get('cleanup_verified') is True and
        value.get('base_k6_commit')==PIN and value.get('stock_release_archive') is False and
        value.get('go_version')=='go version go1.27.2 linux/amd64','unsupported SDK build descriptor')
    for key in ('native','docker'):
        fixture=value.get(key)
        require(isinstance(fixture,dict) and fixture.get('vus')==4 and fixture.get('readings')==4000 and
            fixture.get('common_epoch_verified') is True and fixture.get('scenario_start_has_monotonic') is True,
            'SDK module fixture not completed')
    version=value.get('reported_version')
    require(isinstance(version,str) and 0<len(version)<=4096 and 'k6/x/arrclock_spike [js]' in version,'missing custom executable identity')
    size,sha=binary_hash(path);require(sha==value.get('custom_binary_sha256'),'SDK executable/descriptor SHA mismatch')
    return dict(kind='custom_monotonic_k6_reference',clock_source=CLOCK_SOURCE,path=str(path),bytes=size,sha256=sha,
        descriptor_path=str(meta),descriptor_sha256=hashlib.sha256(raw).hexdigest(),reported_version=version,
        base_k6_commit=PIN,go_version=value['go_version'],source_verified=False)


def recheck(reference):
    require(descriptor(reference['path'])==reference,'monotonic producer reference changed')
