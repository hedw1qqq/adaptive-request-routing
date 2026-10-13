"""Compile and retain a native runner from committed source; never execute it."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from scripts.build_provenance import bounded_command,bounded_document,source_inventory,retain_stream,save_document,require,ProvenanceError
from scripts.image_binary_provenance import file_digest,document

MAX_RUNNER = 128 << 20


def compiler_environment(original):
    env={k:v for k,v in original.items() if not k.upper().startswith(('GO','GIT_','CGO_'))}
    env.update(GOTOOLCHAIN='local',GOWORK='off',GOENV='off',GOFLAGS='',CGO_ENABLED='0')
    return env


def verify_runner_buildinfo(info,version,goos,goarch):
    require(isinstance(info,dict) and info.get('GoVersion')=='go'+version and
            info.get('Path')=='github.com/hedw1qqq/adaptive-request-routing/cmd/experiment' and
            isinstance(info.get('Main'),dict) and info['Main'].get('Path')=='github.com/hedw1qqq/adaptive-request-routing',
            'runner compiler/module mismatch')
    require(isinstance(info.get('Settings'),list),'runner settings missing')
    settings={}
    for setting in info['Settings']:
        require(isinstance(setting,dict) and isinstance(setting.get('Key'),str) and setting['Key'] not in settings,'invalid/duplicate runner build setting')
        settings[setting['Key']]=setting['Value']
    expected={'-buildmode':'exe','-compiler':'gc','-trimpath':'true','CGO_ENABLED':'0','GOOS':goos,'GOARCH':goarch}
    require(goos in ('linux','windows') and goarch=='amd64' and all(settings.get(k)==v for k,v in expected.items()),'runner build settings mismatch')
    return info


def resolve_compiler(tool,env,version):
    query=['env','-json','GOROOT','GOOS','GOARCH','GOVERSION']
    raw,_=bounded_command([tool]+query,env=env,max_stdout=65536)
    first=document(raw); selected=first
    if first['GOVERSION']!='go'+version:
        selected_raw,_=bounded_command([tool]+query,env=env | {'GOTOOLCHAIN':'go'+version},max_stdout=65536)
        selected=document(selected_raw)
        require(selected['GOVERSION']=='go'+version and selected['GOOS'] in ('linux','windows') and selected['GOARCH']=='amd64',
                'pinned runner SDK unavailable')
        root=Path(selected['GOROOT'])
        require(root.is_absolute(),'relative pinned compiler root')
        tool=str(root/'bin'/('go.exe' if selected['GOOS']=='windows' else 'go'))
        require(Path(tool).is_file(),'pinned compiler executable missing')
        raw,_=bounded_command([tool]+query,env=env,max_stdout=65536)
    native=document(raw)
    require(native['GOVERSION']=='go'+version and native['GOOS'] in ('linux','windows') and native['GOARCH']=='amd64','unsupported/unpinned runner compiler')
    return tool,raw,dict(bootstrap=first,selected=selected,requested_version=version)


def verify_payloads(root,proof,expected_names=None):
    declared=proof['artifact_sha256']
    require(isinstance(declared,dict) and 0<len(declared)<=32,'invalid provenance payload set')
    if expected_names is not None: require(set(declared)==set(expected_names),'provenance payload set mismatch')
    for name,digest in declared.items():
        require(isinstance(name,str) and re.fullmatch('[A-Za-z0-9_.-]+',name) and
                isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest),'unsafe provenance reference')
        require(file_digest(Path(root)/name,MAX_RUNNER)==digest,'provenance payload mismatch')
    return declared


def build_runner(build_evidence,output,*,go='go'):
    build_evidence,output=Path(build_evidence).absolute(),Path(output).absolute()
    require(not output.exists(),'runner evidence output exists')
    path=build_evidence/'build-provenance.json'
    build=bounded_document(path,8<<20)
    require(build['kind']=='committed_build_provenance' and build['status']=='built' and
            build['source_dirty'] is False and build['research_results'] is False and
            not (build_evidence/'build-failure.json').exists(),'invalid runner source build')
    verify_payloads(build_evidence,build,('source.tar','snapshot-provenance.json','docker-version.json','build-intent.json','build.stdout','build.stderr','image.id','image-inspect.json'))
    source=build_evidence/'source'
    require(source_inventory(source,build['source_files'])==build['source_inventory_sha256'],'runner source inventory mismatch')
    build_hash=file_digest(path,8<<20)
    tool=shutil.which(go)
    require(tool is not None,'runner Go compiler unavailable')
    env=compiler_environment(os.environ)
    version=build['requested_go_version']
    tool,observed,selection=resolve_compiler(tool,env,version)
    native=document(observed)
    tool_hash=file_digest(Path(tool),MAX_RUNNER)
    output.mkdir(mode=0o700,exist_ok=False)
    binary='experiment.exe' if native['GOOS']=='windows' else 'experiment'
    try:
        retain_stream(output,'compiler-observation.json',observed)
        save_document(output/'compiler-selection.json',selection)
        argv=[tool,'build','-trimpath','-buildvcs=false','-o',str(output/binary),'./cmd/experiment']
        save_document(output/'runner-build-intent.json',dict(schema_version=1,protocol_version=2,research_results=False,
                      commit=build['commit'],source_inventory_sha256=build['source_inventory_sha256'],argv=argv,
                      compiler_sha256=tool_hash,environment_controls={k:env[k] for k in ('GOTOOLCHAIN','GOWORK','GOENV','GOFLAGS','CGO_ENABLED')}))
        stdout,stderr=bounded_command(argv,cwd=source,env=env,timeout=300,evidence_prefix=output/'runner-build')
        retain_stream(output,'runner-build.stdout',stdout); retain_stream(output,'runner-build.stderr',stderr)
        raw,_=bounded_command([tool,'version','-m','-json',str(output/binary)],env=env,max_stdout=1<<20)
        info=verify_runner_buildinfo(document(raw),version,native['GOOS'],native['GOARCH'])
        retain_stream(output,'runner.buildinfo.json',raw)
        require(source_inventory(source,build['source_files'])==build['source_inventory_sha256'] and
                file_digest(path,8<<20)==build_hash and file_digest(Path(tool),MAX_RUNNER)==tool_hash,'runner build dependencies changed')
        files=(binary,'compiler-observation.json','compiler-selection.json','runner-build-intent.json','runner-build.stdout','runner-build.stderr','runner.buildinfo.json')
        hashes={n:file_digest(output/n,MAX_RUNNER) for n in files}
        report=dict(schema_version=1,protocol_version=2,kind='committed_runner_build_provenance',status='compiled',
                    commit=build['commit'],source_inventory_sha256=build['source_inventory_sha256'],build_provenance_sha256=build_hash,
                    binary=binary,binary_sha256=hashes[binary],binary_bytes=(output/binary).stat().st_size,
                    requested_go_version=version,goos=native['GOOS'],goarch=native['GOARCH'],buildinfo=info,
                    compiler_sha256=tool_hash,compiler_verified=True,source_verified=False,runtime_verified=False,
                    resource_verified=False,precision_verified=False,research_results=False,h1_eligible=False,h2_eligible=False,artifact_sha256=hashes)
        save_document(output/'runner-build-provenance.json',report)
        return report
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError) as error:
        save_document(output/'runner-build-failure.json',dict(schema_version=1,protocol_version=2,kind='runner_build_failure',status='failed',
                      research_results=False,compiler_verified=False,source_verified=False))
        if isinstance(error,ProvenanceError): raise
        raise ProvenanceError('runner provenance failed; evidence retained') from error


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-evidence',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--go',default='go')
    a=p.parse_args(); print(json.dumps(build_runner(a.build_evidence,a.output,go=a.go),sort_keys=True))


if __name__=='__main__':
    try: main()
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError):
        print('runner-provenance: IO/contract/budget failure',file=sys.stderr); raise SystemExit(1)
