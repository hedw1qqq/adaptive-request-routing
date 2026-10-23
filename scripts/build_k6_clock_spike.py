"""Build and check the isolated monotonic-clock spike in Linux/WSL; never promote it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
PIN='e0887846143ab176d4b5483c9d52cf3b3e009f1a'
OVERLAYS=('arr_clock_spike.go','arr_clock_spike_test.go')
TOOL=ROOT/'tools/k6-clock-spike'
MAX_NS=2**53-1


def require(ok,reason):
    if not ok:raise ValueError(reason)


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(65536),b''):h.update(chunk)
    return h.hexdigest()


def strict_json(text):
    def pairs(values):
        result={}
        for key,value in values:
            require(key not in result,'duplicate JSON key');result[key]=value
        return result
    return json.loads(text,object_pairs_hook=pairs)


def verify_stream(raw):
    setup=[];vus=[]
    for line in raw.decode('utf-8').splitlines():
        if not line.startswith('{'):continue
        log=strict_json(line)
        require(log.get('level') not in ('error','fatal','panic'),'k6 observation error')
        for prefix,rows in [('CLOCK_SPIKE_SETUP ',setup),('CLOCK_SPIKE_VU ',vus)]:
            if log.get('msg','').startswith(prefix):
                require(log.get('source')=='console','non-console clock record')
                require(bool(setup) if rows is vus else not vus,'clock fixture record order')
                rows.append(strict_json(log['msg'][len(prefix):]))
    require(len(setup)==1 and len(vus)==4,'missing/duplicate clock fixture records')
    require(all(type(r.get('vu')) is int for r in vus) and {r['vu'] for r in vus}=={1,2,3,4},'VU identity mismatch')
    require(all(isinstance(r.get('epoch_id'),str) and re.fullmatch('[0-9a-f]{32}',r['epoch_id']) for r in setup+vus),'invalid clock epoch')
    require(len({r['epoch_id'] for r in setup+vus})==1,'different clock epochs')
    require(setup[0].get('scenario_present') is False and setup[0].get('scenario_access_rejected') is True,'setup scenario was not rejected')
    def ns(value):return type(value) is int and 0<=value<=MAX_NS
    require(ns(setup[0].get('now_ns')),'invalid setup ns')
    for r in setup+vus:
        require(r.get('kind')=='arrclock_feasibility_custom' and r.get('research_results') is False and r.get('accuracy_verified') is False,'not a descriptive clock spike')
        require(r.get('epoch_has_monotonic') is True,'epoch lost monotonic component')
        require(r.get('go_version')=='go1.27.2','wrong observed Go toolchain')
    for r in vus:
        require(r.get('scenario_has_monotonic') is True and r.get('scenario_present') is True,'scenario lost monotonic component')
        require(r.get('backwards_js_wall_fixture') is True and type(r.get('readings')) is int and r['readings']==1000,'fixture coverage mismatch')
        require(ns(r.get('minimum_delta_ns')) and ns(r.get('scenario_origin_ns')) and ns(r.get('terminal_ns')),'unsafe clock values')
        require(setup[0]['now_ns']<=r['scenario_origin_ns']<=r['terminal_ns'],'clock order mismatch')
    require(len({r['scenario_origin_ns'] for r in vus})==1,'different scenario origins')
    return dict(vus=4,readings=4000,common_epoch_verified=True,scenario_start_has_monotonic=True,
        setup_no_scenario_rejected=True,backwards_js_wall_fixture=True,
        minimum_observed_delta_ns=min(r['minimum_delta_ns'] for r in vus),accuracy_verified=False)


def validate_sdk(sdk):
    def git(*args):return subprocess.check_output(['git','-C',str(sdk),*args],timeout=60).decode().strip()
    require(Path(git('rev-parse','--show-toplevel')).resolve()==sdk,'SDK must be the exact repository root')
    require(git('rev-parse','HEAD')==PIN,'wrong k6 source commit')
    require(not git('diff','--name-only','HEAD','--'),'modified tracked SDK source')
    other=set(filter(None,git('ls-files','--others','--exclude-standard').splitlines()))
    require(other<=set(OVERLAYS),'SDK has foreign untracked files')
    require((sdk/'vendor/modules.txt').is_file() and (sdk/'go.mod').read_text().startswith('module go.k6.io/k6/v2\n'),'missing pinned SDK/vendor')
    for name in OVERLAYS:
        dest=sdk/name
        require(not dest.exists() or dest.is_file() and not dest.is_symlink() and dest.read_bytes()==(TOOL/name).read_bytes(),'foreign SDK overlay')


def write_json(path,value):
    with path.open('x',encoding='utf-8') as stream:json.dump(value,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')


def owned_command(args,*,cwd,env,timeout):
    process=subprocess.Popen(args,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    try:stdout,stderr=process.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired,KeyboardInterrupt) as error:
        # Go may have compiler/linker children. Stop the entire owned group
        # before publishing hashes of a possibly partial executable.
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        stdout,stderr=process.communicate()
        error.stdout=stdout;error.stderr=stderr
        raise
    return subprocess.CompletedProcess(args,process.returncode,stdout,stderr)


def run(sdk,output,go):
    sdk=Path(sdk).resolve();output=Path(output).resolve()
    require(sys.platform=='linux','run this Linux builder in Linux/WSL')
    require(output.is_relative_to(ROOT/'experiment-data') and not output.exists(),'use a fresh experiment-data directory')
    require(not output.is_relative_to(sdk) and not sdk.is_relative_to(output),'SDK/output overlap')
    validate_sdk(sdk)
    env=os.environ.copy();env.update(GOTOOLCHAIN='local',GOMAXPROCS='4',CGO_ENABLED='0')
    version=subprocess.check_output([go,'version'],env=env,timeout=15).decode().strip()
    require(re.fullmatch(r'go version go1\.27\.2 linux/amd64',version) is not None,'requires pinned Go1.27.2 linux/amd64')
    # Source snapshots are artifacts, not packages of the parent Go module.
    data_root=ROOT/'experiment-data';data_root.mkdir(exist_ok=True)
    boundary=data_root/'go.mod'
    if not boundary.exists():
        with boundary.open('x',encoding='utf-8') as stream:stream.write('module local.invalid/adaptive-request-routing-artifacts\n\ngo 1.27.2\n')
    require(boundary.is_file() and not boundary.is_symlink(),'unsafe artifact module boundary')
    output.mkdir(parents=True);records=[];name=None;cleanup_error=None
    report=dict(kind='k6_monotonic_module_feasibility',schema_version=1,research_results=False,accuracy_verified=False,
        source_verified=False,default_producer_changed=False,native_error_bound_ns=None,provisional_C_ref_rps=None,
        h1_eligible=False,h2_eligible=False,status='failed',failure=None,native=None,docker=None,cleanup_verified=True,
        base_k6_commit=PIN,go_version=version,stock_release_archive=False)
    def capture(label,args,timeout=240):
        begin=time.monotonic_ns()
        try:r=owned_command(args,cwd=sdk,env=env,timeout=timeout)
        except (subprocess.TimeoutExpired,KeyboardInterrupt) as e:
            (output/(label+'.stdout')).write_bytes(e.stdout or b'');(output/(label+'.stderr')).write_bytes(e.stderr or b'');raise
        (output/(label+'.stdout')).write_bytes(r.stdout);(output/(label+'.stderr')).write_bytes(r.stderr)
        records.append(dict(label=label,command=args,returncode=r.returncode,elapsed_ns=time.monotonic_ns()-begin))
        require(r.returncode==0,label+' exit '+str(r.returncode));return r.stdout
    try:
        for filename in OVERLAYS:
            data=(TOOL/filename).read_bytes();dest=sdk/filename
            if not dest.exists():
                with dest.open('xb') as stream:stream.write(data)
            (output/filename).write_bytes(data)
        (output/'builder.py').write_bytes(Path(__file__).read_bytes())
        (output/'selftest.mjs').write_bytes((TOOL/'selftest.mjs').read_bytes())
        files=OVERLAYS+('go.mod','go.sum','vendor/modules.txt','js/modules/modules.go','lib/executor/helpers.go','lib/executor/ramping_arrival_rate.go')
        hashes={f:digest(sdk/f) for f in files}
        write_json(output/'source-observation.json',dict(base_commit=PIN,worktree_sha256=hashes,
            builder_sha256=digest(Path(__file__)),selftest_sha256=digest(TOOL/'selftest.mjs'),
            source_verified=False,research_results=False))
        capture('unit-test',[go,'test','-mod=vendor','-p','2','-trimpath','-tags=arrclock_spike','.','-run','^TestARRClock','-count=1','-v'])
        binary=output/'k6-clock-spike'
        capture('build',[go,'build','-mod=vendor','-p','2','-trimpath','-tags=arrclock_spike',
            '-ldflags=-X go.k6.io/k6/v2/internal/build.BuildOrigin=arrclock-feasibility','-o',str(binary),'.'])
        with binary.open('rb') as stream:elf=stream.read(4)
        require(binary.stat().st_size<=128<<20 and elf==b'\x7fELF','invalid/oversized Linux executable')
        capture('go-build-info',[go,'version','-m',str(binary)])
        reported=capture('binary-version',[str(binary),'version']).decode()
        flags=['run','--quiet','--no-usage-report','--summary-mode','disabled','--log-format=json','--log-output=stdout']
        report['native']=verify_stream(capture('native',[str(binary),*flags,str(output/'selftest.mjs')],30))
        lock=json.loads((ROOT/'infra/images.lock.json').read_text())
        image=lock['images']['runtime']['reference']
        require(re.fullmatch(r'[a-z0-9./_-]+@sha256:[0-9a-f]{64}',image) is not None,'unpinned runtime image')
        name='arr-clockspike-'+uuid.uuid4().hex[:12]
        existing=subprocess.check_output(['docker','ps','-aq','--filter','name=^/'+name+'$'],timeout=15)
        require(not existing.strip(),'owned-name collision')
        report['cleanup_verified']=False
        args=['docker','run','--name',name,'--label','arr.clock-spike='+name,'--network','none','--read-only',
            '--cpus','2','--memory','2g','--env','GOMAXPROCS=4','--mount','type=bind,source='+str(output)+',target=/diag,readonly',
            '--entrypoint','/diag/k6-clock-spike',image,*flags,'/diag/selftest.mjs']
        report['docker']=verify_stream(capture('docker',args,30))
        validate_sdk(sdk)
        require(all(digest(sdk/f)==sha for f,sha in hashes.items()),'SDK source changed during build/checks')
        report.update(status='feasibility_observed',custom_binary_sha256=digest(binary),reported_version=reported)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        report['failure']=type(error).__name__+': '+str(error)
    except KeyboardInterrupt:
        report.update(status='aborted',failure='KeyboardInterrupt');raise
    finally:
        if name is not None and report['cleanup_verified'] is False:
            try:
                owned=json.loads(capture('docker-inspect',['docker','inspect',name],15))
                require(len(owned)==1 and owned[0]['Name']=='/'+name and owned[0]['Config']['Labels'].get('arr.clock-spike')==name,'container ownership mismatch')
                capture('docker-remove',['docker','rm','-f',owned[0]['Id']],15)
                require(not capture('docker-after',['docker','ps','-aq','--filter','label=arr.clock-spike='+name],15).strip(),'owned container remains')
                report['cleanup_verified']=True
            except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:cleanup_error=str(error)
        if cleanup_error:report.update(status='failed',cleanup_error=cleanup_error)
        write_json(output/'commands.json',dict(records=records,research_results=False))
        write_json(output/'report.json',report)
        files=sorted(output.iterdir());require(len(files)<64 and all(p.is_file() for p in files),'output file bound')
        total=sum(p.stat().st_size for p in files);require(total<=(256<<20)-65536,'output byte bound')
        entries=[dict(path=p.name,bytes=p.stat().st_size,sha256=digest(p)) for p in files]
        manifest=output/'manifest.json'
        write_json(manifest,dict(kind='k6_clock_tool_file_manifest',schema_version=1,research_results=False,
            independent_backup=False,files=entries,total_bytes=total))
        checksums=''.join(e['sha256']+'  '+e['path']+'\n' for e in entries)
        (output/'SHA256SUMS').write_text(checksums+digest(manifest)+'  manifest.json\n',encoding='utf-8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--sdk',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--go',default='go')
    args=p.parse_args()
    try:report=run(args.sdk,args.output,args.go)
    except (OSError,ValueError,subprocess.SubprocessError) as error:print(str(error),file=sys.stderr);return 2
    print(json.dumps(report,sort_keys=True));return 0 if report['status']=='feasibility_observed' else 1


if __name__=='__main__':raise SystemExit(main())
