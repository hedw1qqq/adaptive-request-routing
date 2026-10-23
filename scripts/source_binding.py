"""Offline app/generator/runner source binding; never a scientific validity seal."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

from scripts.artifact_retention import inventory,index_bytes,source_file
from scripts.build_provenance import bounded_document,bounded_command,git_command,tree_entries,source_inventory,require
from scripts.image_binary_provenance import parse_image_export,verify_buildinfo,file_digest,document,MAX_ARCHIVE
from scripts.runner_provenance import verify_payloads,verify_runner_buildinfo,MAX_RUNNER
from scripts.verify_run import RunReader, read_receipt
from scripts.generator_input_observation import audit_generator_inputs
from scripts.validate_contracts import validate_document


def single_inspection(value):
    require(isinstance(value,list) and len(value)==1 and isinstance(value[0],dict),'ambiguous/malformed source image inspection')
    return value[0]


def verify_runner_observations(proof,before,after,run_id):
    fields={'schema_version','protocol_version','kind','run_id','phase','status','bytes','sha256','go_version','goos','goarch','research_results'}
    for value,phase,status in ((before,'before','captured'),(after,'after','unchanged')):
        require(isinstance(value,dict) and set(value)==fields and type(value['schema_version']) is int and value['schema_version']==1 and
                type(value['protocol_version']) is int and value['protocol_version']==2 and value['kind']=='runner_executable_observation' and
                value['run_id']==run_id and value['phase']==phase and value['status']==status and value['research_results'] is False and
                type(value['bytes']) is int and value['bytes']==proof['binary_bytes'] and value['sha256']==proof['binary_sha256'] and
                value['go_version']=='go'+proof['requested_go_version'] and value['goos']==proof['goos'] and value['goarch']==proof['goarch'],
                'run runner identity mismatch')


def verify_committed_source(repo,root,build):
    require(build['source_dirty'] is False and build['source_kind']=='git_commit_snapshot' and
            isinstance(build['commit'],str) and re.fullmatch('[0-9a-f]{40}',build['commit']), 'uncommitted source proof')
    commit=build['commit']
    require(git_command(repo,'rev-parse','--verify',commit+'^{commit}').decode('ascii').strip()==commit,'source commit unresolved')
    entries=tree_entries(git_command(repo,'ls-tree','-rlz',commit),2000,64<<20)
    require([{k:e[k] for k in ('path','mode','blob','bytes')} for e in build['source_files']]==entries,'source Git tree mismatch')
    require(source_inventory(root/'source',build['source_files'])==build['source_inventory_sha256'],'source inventory mismatch')
    for entry in entries:
        digest=hashlib.sha1(b'blob '+str(entry['bytes']).encode()+b'\x00',usedforsecurity=False)
        with source_file(root/'source'/entry['path']) as source:
            while chunk:=source.read(65536): digest.update(chunk)
        require(digest.hexdigest()==entry['blob'],'source bytes differ from Git object')
    snapshot=bounded_document(root/'snapshot-provenance.json',8<<20)
    require(snapshot['status']=='prepared' and snapshot['image_id'] is None and all(snapshot[key]==build[key] for key in
            ('schema_version','protocol_version','kind','research_results','commit','source_kind','source_dirty','source_files',
             'source_inventory_sha256','source_tar_sha256')),'snapshot/build source mismatch')
    require(build['artifact_sha256']['source.tar']==build['source_tar_sha256'],'source archive binding mismatch')


def verify_owned_app_chain(build,binary,receipt,config,spec,ownership,settings):
    run=receipt['run_id']
    require(isinstance(spec,dict) and isinstance(spec.get('services'),dict) and spec['services'] and
            all(isinstance(v,dict) for v in spec['services'].values()) and isinstance(ownership,list) and ownership and
            all(isinstance(v,dict) for v in ownership) and isinstance(settings,list) and all(isinstance(v,dict) for v in settings),
            'missing/malformed owned source records')
    names=set(spec['services'])
    require({r['service'] for r in settings}==names and len(settings)==len(names),'source settings service set mismatch')
    created=[r for r in ownership if r['phase']=='created']
    require(len(created)==1 and created[0]['creation_verified'] is True and set(created[0]['container_ids'])==names,'unverified source creation')
    ids=list(created[0]['container_ids'].values())
    require(len(set(ids))==len(ids) and all(isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x) for x in ids),'invalid source container IDs')
    for row in ownership:
        require(row['run_id']==run and row['project']==receipt['project'] and row['context']==build['context']==binary['context'] and
                row['daemon_id']==build['daemon_id']==binary['daemon_id'],'source daemon/run mismatch')
    require(receipt['cleanup_verified'] is True and ownership[-1]['phase']=='removed' and ownership[-1]['cleanup_verified'] is True and
            ownership[-1]['container_ids']==ownership[-1]['network_ids']=={},'source run not safely closed')
    apps={'router','clock-relay'} | {e['id'] for e in config['replicas']['endpoints']}
    require(apps <= names,'missing source app services')
    for row in settings:
        name=row['service']; want=spec['services'][name]
        require(row['container_id']==created[0]['container_ids'][name] and 'env' not in row,'source container/settings mismatch')
        if name in apps:
            role='replica' if name not in ('router','clock-relay') else name
            require(want['image']==row['image_id']==build['image_id']==binary['image_id'] and want['platform']=='linux/amd64' and
                    want['entrypoint']==row['entrypoint']==['/'+role] and want['command']==row['command'] and
                    row['read_only'] is True and row['source_paths_match'] is True,'source app execution mismatch')
            for mount in want.get('volumes',[]):
                require(mount['target'] not in ('/','/router','/replica','/clock-relay'),'executable mount override')
    generator=spec['services']['generator']
    volumes=generator['volumes']
    require(isinstance(volumes,list) and all(isinstance(v,dict) and isinstance(v.get('source'),str) for v in volumes), 'invalid generator source mounts')
    data=[v for v in volumes if v['target']=='/data']; scripts=[v for v in volumes if v['target']=='/work/load']
    require(len(data)==len(scripts)==1 and scripts[0]['source']==data[0]['source'].rstrip('/')+'/load' and
            scripts[0]['type']=='bind' and scripts[0]['read_only'] is True,'unowned generator scripts mount')
    observed=[r for r in settings if r['service']=='generator'][0]
    require(observed['source_paths_match'] is True,'generator mount source unverified')
    require('entrypoint' not in observed and 'command' not in observed,'unexpected generator settings execution override')
    require(isinstance(generator.get('command'),list) and generator['command'] and
            generator['command'][-1]=='/work/load/workload.mjs','generator script entry mismatch')


def verify_generator_execution(build,receipt,spec,settings,states):
    expected=['run','--config','/data/k6-config.json','--quiet','--no-usage-report','--new-machine-readable-summary=false',
              '--log-format=json','--log-output=stdout','/work/load/workload.mjs']
    require(spec['services']['generator']['command']==expected and isinstance(states,list) and states,'missing/unregistered generator execution')
    observed=[r for r in settings if r['service']=='generator']
    require(len(observed)==1,'ambiguous generator execution settings')
    observed=observed[0]
    started=False
    for row in states:
        require(isinstance(row,dict) and isinstance(row.get('inspection'),dict) and isinstance(row['inspection'].get('container'),dict),'malformed generator execution')
        value=row['inspection']; c=value['container']
        require(row['context']==build['context'] and row['daemon_id']==build['daemon_id'] and value['path']=='k6' and value['args']==expected and
                c['container_id']==observed['container_id'] and c['image_id']==observed['image_id'] and
                c['run_id']==receipt['run_id'] and c['project']==receipt['project'] and c['service']==c['role']=='generator',
                'generator actual execution mismatch')
        started=started or c['started_utc'] not in ('','0001-01-01T00:00:00Z')
    require(started,'generator execution never observed')


def bind_source(repo,build_root,binary_root,runner_root,run_root,*,go='go'):
    roots=[Path(x).absolute() for x in (build_root,binary_root,runner_root,run_root)]
    build_root,binary_root,runner_root,run_root=roots
    report=dict(schema_version=1,protocol_version=2,kind='owned_run_source_binding',scope='app_generator_runner',status='unknown',
                source_verified=False,runtime_verified=False,resource_verified=False,precision_verified=False,
                research_results=False,h1_eligible=False,h2_eligible=False,reasons=[])
    if (run_root/'execution-receipt.json').is_file():
        try:
            receipt=bounded_document(run_root/'execution-receipt.json',1<<20)
            if receipt.get('kind') in ('native_monotonic_functional_execution','owned_compose_monotonic_functional_execution'):
                before=inventory(run_root)
                reader=RunReader(run_root,{e['path']:e['sha256'] for e in before['files']},200000)
                receipt=read_receipt(reader)
                require(inventory(run_root)==before,'monotonic run changed during source check')
                report.update(run_id=receipt['run_id'],reasons=['monotonic_executable_source_binding_unsupported'],
                              run_inventory_sha256=hashlib.sha256(index_bytes(before)).hexdigest())
                return report
        except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError):
            report.update(status='fail',reasons=['source_dependency_or_identity_invalid'])
            return report
    required=((build_root,'build-provenance.json'),(binary_root,'binary-provenance.json'),(runner_root,'runner-build-provenance.json'),
              (run_root,'execution-receipt.json'),(run_root,'runner-executable-before.json'),(run_root,'runner-executable-after.json'))
    if any((root/name).exists() for root,name in ((build_root,'build-failure.json'),(binary_root,'binary-failure.json'),(runner_root,'runner-build-failure.json'))):
        report.update(status='fail',reasons=['failed_source_capture']); return report
    if not all((root/name).is_file() for root,name in required):
        report['reasons']=['missing_required_source_evidence']; return report
    try:
        build,binary,runner=[bounded_document(root/name,8<<20) for root,name in required[:3]]
        hashes={name:file_digest(root/name,8<<20) for root,name in required[:3]}
        for value,kind,status in ((build,'committed_build_provenance','built'),(binary,'image_binary_provenance','captured'),(runner,'committed_runner_build_provenance','compiled')):
            require(type(value['schema_version']) is int and value['schema_version']==1 and type(value['protocol_version']) is int and value['protocol_version']==2 and
                    value['kind']==kind and value['status']==status and value['research_results'] is False,'unsupported source proof')
            require(all(value[key] is False for key in ('runtime_verified','resource_verified','h1_eligible','h2_eligible')),'source proof promoted prerequisites')
        require(binary['compiler_verified'] is True and runner['compiler_verified'] is True and
                binary['source_verified'] is False and runner['source_verified'] is False,'unverified/circular compiler source proof')
        require(not any((root/name).exists() for root,name in ((build_root,'build-failure.json'),(binary_root,'binary-failure.json'),(runner_root,'runner-build-failure.json'))),'failed source capture')
        require(build['commit']==binary['commit']==runner['commit'] and build['source_inventory_sha256']==runner['source_inventory_sha256'] and
                binary['build_provenance_sha256']==runner['build_provenance_sha256']==hashes['build-provenance.json'],'cross-proof source mismatch')
        build_names=('source.tar','snapshot-provenance.json','docker-version.json','build-intent.json','build.stdout','build.stderr','image.id','image-inspect.json')
        binary_names=('image.tar','image-inspect-before.json','image-inspect-after.json','go-decoder-version.txt','router','router.buildinfo.json','replica','replica.buildinfo.json','clock-relay','clock-relay.buildinfo.json')
        require(runner['binary'] in ('experiment','experiment.exe'),'unsafe runner binary name')
        runner_names=(runner['binary'],'compiler-observation.json','compiler-selection.json','runner-build-intent.json','runner-build.stdout','runner-build.stderr','runner.buildinfo.json')
        for root,proof,names in ((build_root,build,build_names),(binary_root,binary,binary_names),(runner_root,runner,runner_names)): verify_payloads(root,proof,names)
        verify_committed_source(Path(repo).absolute(),build_root,build)
        lock=bounded_document(build_root/'source/infra/images.lock.json')
        toolchain=bounded_document(build_root/'source/toolchain.lock.json')
        require(build['requested_go_version']==runner['requested_go_version']==toolchain['go'] and
                build['builder_reference']==lock['images']['builder']['reference'] and build['runtime_reference']==lock['images']['runtime']['reference'],'source toolchain mismatch')
        inspected=single_inspection(bounded_document(binary_root/'image-inspect-before.json'))
        with source_file(binary_root/'image.tar') as source: raw=source.read(MAX_ARCHIVE+1)
        parsed=parse_image_export(raw,inspected)
        require(parsed['image_id']==build['image_id']==binary['image_id'] and parsed['config_id']==binary['config_id'] and
                parsed['manifest_id']==binary['manifest_id'],'image export identity mismatch')
        labels=parsed['config']['config']['Labels']
        require(labels['org.opencontainers.image.revision']==build['commit'] and labels['dev.arr.source_inventory_sha256']==build['source_inventory_sha256'],'image source label mismatch')
        decoder=shutil.which(go); require(decoder is not None,'source Go decoder unavailable')
        for role,data in parsed['binaries'].items():
            require(file_digest(binary_root/role,16<<20)==hashlib.sha256(data).hexdigest()==binary['binaries'][role]['sha256'],'retained image binary mismatch')
            raw_info,_=bounded_command([decoder,'version','-m','-json',str(binary_root/role)],max_stdout=1<<20)
            info=verify_buildinfo(document(raw_info),role,toolchain['go'])
            require(info==binary['binaries'][role]['buildinfo']==bounded_document(binary_root/(role+'.buildinfo.json')),'image binary buildinfo mismatch')
        require(file_digest(runner_root/runner['binary'],MAX_RUNNER)==runner['binary_sha256']==runner['artifact_sha256'][runner['binary']] and
                (runner_root/runner['binary']).stat().st_size==runner['binary_bytes'],'runner binary identity mismatch')
        raw_info,_=bounded_command([decoder,'version','-m','-json',str(runner_root/runner['binary'])],max_stdout=1<<20)
        require(verify_runner_buildinfo(document(raw_info),toolchain['go'],runner['goos'],runner['goarch'])==runner['buildinfo']==bounded_document(runner_root/'runner.buildinfo.json'),'runner buildinfo mismatch')
        before=inventory(run_root)
        reader=RunReader(run_root,{e['path']:e['sha256'] for e in before['files']},200000)
        receipt=reader.document('execution-receipt.json','compose-execution'); config=reader.document('resolved-config.json','config')
        verify_runner_observations(runner,reader.document('runner-executable-before.json'),reader.document('runner-executable-after.json'),receipt['run_id'])
        spec,settings=reader.document('compose.json'),reader.document('settings.json')
        verify_owned_app_chain(build,binary,receipt,config,spec,reader.rows('ownership.jsonl'),settings)
        verify_generator_execution(build,receipt,spec,settings,reader.rows('generator-states.jsonl'))
        inputs=audit_generator_inputs(reader.document('generator-source-before.json'),reader.document('generator-source-after.json'),
                    {n:reader.bytes(n) for n in ('generator-core.mjs','generator-workload.mjs','input/load/core.mjs','input/load/workload.mjs')})
        entries={e['path']:e for e in build['source_files']}
        for name,identity in inputs['files'].items():
            require(identity['sha256']==entries['load/'+name]['sha256'] and identity['bytes']==entries['load/'+name]['bytes'],'generator source commit mismatch')
        require(reader.document('compose.json')['services']['generator']['image']==lock['images']['k6']['reference'],'generator pinned image mismatch')
        require(inventory(run_root)==before,'run changed during source binding')
        verify_committed_source(Path(repo).absolute(),build_root,build)
        for root,proof,names in ((build_root,build,build_names),(binary_root,binary,binary_names),(runner_root,runner,runner_names)): verify_payloads(root,proof,names)
        require(all(file_digest(root/name,8<<20)==hashes[name] for root,name in required[:3]),'source proofs changed')
        report.update(status='pass',source_verified=True,reasons=[],run_id=receipt['run_id'],commit=build['commit'],image_id=build['image_id'],
                      source_inventory_sha256=build['source_inventory_sha256'],proof_sha256=hashes,
                      run_inventory_sha256=hashlib.sha256(index_bytes(before)).hexdigest(),runner_sha256=runner['binary_sha256'])
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError):
        report.update(status='fail',source_verified=False,reasons=['source_dependency_or_identity_invalid'])
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path.cwd())
    for name in ('build','binary','runner','run'): p.add_argument('--'+name+'-root',type=Path,required=True)
    p.add_argument('--go',default='go'); a=p.parse_args()
    r=bind_source(a.repo,a.build_root,a.binary_root,a.runner_root,a.run_root,go=a.go)
    print(json.dumps(r,sort_keys=True)); return 0 if r['status']=='pass' else 1


if __name__=='__main__': raise SystemExit(main())
