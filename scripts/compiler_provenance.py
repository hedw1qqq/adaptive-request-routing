"""Source-bound bulk compiler replay. Never a runtime or scientific seal."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

from scripts.artifact_retention import inventory,index_bytes,source_file
from scripts.build_provenance import bounded_command,bounded_document,save_document,retain_stream
from scripts.image_binary_provenance import file_digest,document
from scripts.runner_provenance import compiler_environment,resolve_compiler,verify_payloads,verify_runner_buildinfo,MAX_RUNNER
from scripts.source_binding import verify_committed_source
from scripts.validate_contracts import require
from scripts.verify_run import parse_document,gate

BUILD_NAMES=('source.tar','snapshot-provenance.json','docker-version.json','build-intent.json','build.stdout','build.stderr','image.id','image-inspect.json')
RUNNER_NAMES=('compiler-observation.json','compiler-selection.json','runner-build-intent.json','runner-build.stdout','runner-build.stderr','runner.buildinfo.json')
RESPONSE_BYTES=64<<20
CAPTURE_BYTES=256<<20
ERRORS=(OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError)


class CompilerMissing(ValueError):
    pass


def compiler_dependencies(evidence):
    build_root,runner_root=Path(evidence['build_root']).absolute(),Path(evidence['runner_root']).absolute()
    for root,name in ((build_root,'build-failure.json'),(runner_root,'runner-build-failure.json')):
        require(not (root/name).exists(),'failed compiler source capture')
    if not (build_root/'build-provenance.json').is_file() or not (runner_root/'runner-build-provenance.json').is_file():
        raise CompilerMissing('compiler_build_or_runner_evidence_missing')
    build=bounded_document(build_root/'build-provenance.json',8<<20)
    runner=bounded_document(runner_root/'runner-build-provenance.json',8<<20)
    for value,kind,status in ((build,'committed_build_provenance','built'),(runner,'committed_runner_build_provenance','compiled')):
        require(type(value['schema_version']) is int and value['schema_version']==1 and type(value['protocol_version']) is int and
                value['protocol_version']==2 and value['kind']==kind and value['status']==status and
                all(value[k] is False for k in ('research_results','runtime_verified','resource_verified','h1_eligible','h2_eligible')),
                'invalid compiler source proof')
    require(runner['compiler_verified'] is True and runner['source_verified'] is False and runner['precision_verified'] is False,
            'circular/unverified runner compiler proof')
    require(runner['binary'] in ('experiment','experiment.exe'),'unsafe compiler binary name')
    if runner['goos']!=('windows' if os.name=='nt' else 'linux'):
        raise CompilerMissing('compiler_host_mismatch')
    require(build['commit']==runner['commit'] and build['source_inventory_sha256']==runner['source_inventory_sha256'] and
            file_digest(build_root/'build-provenance.json',8<<20)==runner['build_provenance_sha256'],'compiler cross-proof mismatch')
    verify_payloads(build_root,build,BUILD_NAMES)
    verify_payloads(runner_root,runner,(runner['binary'],)+RUNNER_NAMES)
    verify_committed_source(Path(evidence['repo']).absolute(),build_root,build)
    lock=bounded_document(build_root/'source/toolchain.lock.json')
    version=lock['go']
    require(build['requested_go_version']==runner['requested_go_version']==version,'compiler lock mismatch')
    intent=bounded_document(runner_root/'runner-build-intent.json')
    controls=dict(GOTOOLCHAIN='local',GOWORK='off',GOENV='off',GOFLAGS='',CGO_ENABLED='0')
    argv=intent['argv']
    require(intent['schema_version']==1 and intent['protocol_version']==2 and intent['research_results'] is False and
            intent['commit']==build['commit'] and intent['source_inventory_sha256']==build['source_inventory_sha256'] and
            intent['compiler_sha256']==runner['compiler_sha256'] and intent['environment_controls']==controls and
            isinstance(argv,list) and len(argv)==7 and all(isinstance(x,str) and x and '\x00' not in x for x in argv) and
            argv[1:5]==['build','-trimpath','-buildvcs=false','-o'] and argv[6]=='./cmd/experiment' and
            Path(argv[5]).name==runner['binary'],'unsupported compiler build intent')
    tool=shutil.which(evidence.get('go','go'))
    if tool is None: raise CompilerMissing('native_go_compiler_unavailable')
    env=compiler_environment(os.environ)
    tool,observed,_=resolve_compiler(tool,env,version)
    native=document(observed)
    if native['GOOS']!=runner['goos'] or native['GOARCH']!=runner['goarch']:
        raise CompilerMissing('compiler_host_mismatch')
    recorded=bounded_document(runner_root/'compiler-observation.json')
    require(all(recorded[k]==native[k] for k in ('GOOS','GOARCH','GOVERSION')),'recorded compiler platform/version mismatch')
    tool_sha=file_digest(Path(tool),MAX_RUNNER)
    require(tool_sha==runner['compiler_sha256'],'native compiler bytes differ')
    binary=runner_root/runner['binary']
    require(file_digest(binary,MAX_RUNNER)==runner['binary_sha256'] and binary.stat().st_size==runner['binary_bytes'],
            'runner binary mismatch')
    raw,_=bounded_command([tool,'version','-m','-json',str(binary)],env=env,max_stdout=1<<20)
    info=verify_runner_buildinfo(document(raw),version,native['GOOS'],native['GOARCH'])
    require(info==runner['buildinfo']==bounded_document(runner_root/'runner.buildinfo.json'),'runner buildinfo mismatch')
    require(all(dep.get('Replace') is None for dep in info.get('Deps',[])),'external replaced compiler dependency')
    fingerprint=dict(commit=build['commit'],source_inventory_sha256=build['source_inventory_sha256'],
        build_proof_sha256=file_digest(build_root/'build-provenance.json',8<<20),
        runner_proof_sha256=file_digest(runner_root/'runner-build-provenance.json',8<<20),
        compiler_sha256=tool_sha,runner_sha256=runner['binary_sha256'],go=version,goos=native['GOOS'],goarch=native['GOARCH'])
    return dict(fingerprint=fingerprint,tool=tool,env=env,source=build_root/'source',binary=runner['binary'],buildinfo=info)


def replay_requests(report):
    return [dict(block_index=entry['block_index'],job_index=entry['job_index'],run_id=run) for run,entry in report['runs'].items()]


def compare_replay(result,captured,schedule,report):
    require(isinstance(result,dict) and set(result)=={'schema_version','protocol_version','kind','source_verified','research_results',
            'execution_authorized','plan','schedule','resolutions'},'compiler response fields differ')
    require(type(result['schema_version']) is int and result['schema_version']==1 and type(result['protocol_version']) is int and
            result['protocol_version']==2 and result['kind']=='protocol2_compiler_replay' and
            all(result[k] is False for k in ('source_verified','research_results','execution_authorized')),'compiler response overclaimed')
    require(result['plan']==parse_document(captured['plan_json']) and result['schedule']==schedule,'full compiler plan/schedule differ')
    requests=replay_requests(report)
    require(isinstance(result['resolutions'],list) and len(result['resolutions'])==len(requests),'compiler request count differs')
    for expected,actual in zip(requests,result['resolutions']):
        require(isinstance(actual,dict) and set(actual)=={'request','resolution'} and actual['request']==expected and
                actual['resolution']==report['runs'][expected['run_id']]['canonical_job'],'full compiler resolution differs')


def safe_output(root,evidence,registration_root=None):
    output=Path(evidence['output']).absolute()
    require(not output.exists() and not output.is_symlink(),'compiler output must be fresh')
    for source in (root,evidence['build_root'],evidence['runner_root'],registration_root):
        if source is None: continue
        a,b=output.resolve(),Path(source).resolve()
        require(not a.is_relative_to(b) and not b.is_relative_to(a),'compiler output overlaps sources')
    return output


def capture_from_audit(root,report,evidence,*,registration_evidence_root=None,max_files=10000,max_bytes=1<<30):
    from scripts.batch_verification import registration_guard_for_report
    root=Path(root).absolute();output=safe_output(root,evidence,registration_evidence_root)
    output.mkdir(mode=0o700)
    proof=dict(schema_version=1,protocol_version=2,kind='source_bound_compiler_replay',status='unknown',reasons=[],
        compiler_source_verified=False,runtime_verified=False,resource_verified=False,precision_verified=False,
        research_results=False,h1_eligible=False,h2_eligible=False,artifact_sha256={})
    stage='input_prerequisites'
    try:
        required=('integrity','schedule','ledger','run_binding','canonical_plan_binding','prepared_inputs')
        states=[report['gates'][name]['status'] for name in required]
        require('fail' not in states,'compiler input join failed')
        if 'unknown' in states: raise CompilerMissing('canonical_compiler_inputs_not_verified')
        before=inventory(root,max_files=max_files,max_bytes=max_bytes,verify_receipts=False)
        require(hashlib.sha256(index_bytes(before)).hexdigest()==report['input_inventory_sha256'],'compiler input inventory changed')
        hashes={entry['path']:entry['sha256'] for entry in before['files']}
        def copied(name,limit):
            with source_file(root/name) as source: raw=source.read(limit+1)
            require(len(raw)<=limit and hashlib.sha256(raw).hexdigest()==hashes[name],'compiler input copy changed/bound')
            retain_stream(output,name,raw)
            return raw
        captured_raw=copied('batch-inputs.json',8<<20);schedule_raw=copied('batch-schedule.json',1<<20)
        captured=parse_document(captured_raw.decode('utf-8'));schedule=parse_document(schedule_raw.decode('utf-8'))
        if captured['registration'] is not None and schedule['plan']['e09_source'] is not None:
            state=report['gates']['registration_reference_integrity']['status']
            require(state!='fail','referenced pilot evidence invalid')
            if state!='pass': raise CompilerMissing('referenced_pilot_evidence_not_verified')
        proof.update(input_inventory_sha256=report['input_inventory_sha256'],prepared_inputs_sha256=report['prepared_inputs_sha256'],
                     schedule_sha256=report['schedule_sha256'],registration_reference_observation=report.get('registration_reference_observation'))
        stage='source_dependencies';deps=compiler_dependencies(evidence)
        proof['compiler_fingerprint']=deps['fingerprint']
        stage='rebuild'
        executable=output/deps['binary']
        argv=[deps['tool'],'build','-trimpath','-buildvcs=false','-o',str(executable),'./cmd/experiment']
        save_document(output/'rebuild-intent.json',dict(argv=argv,commit=deps['fingerprint']['commit'],research_results=False))
        bounded_command(argv,cwd=deps['source'],env=deps['env'],timeout=300,max_stdout=8<<20,evidence_prefix=output/'rebuild')
        require(file_digest(executable,MAX_RUNNER)==deps['fingerprint']['runner_sha256'],'rebuilt compiler binary differs')
        raw,_=bounded_command([deps['tool'],'version','-m','-json',str(executable)],env=deps['env'],max_stdout=1<<20)
        require(document(raw)==deps['buildinfo'],'rebuilt compiler metadata differs')
        retain_stream(output,'rebuild.buildinfo.json',raw)
        stage='replay'
        requests=replay_requests(report)
        retain_stream(output,'requests.json',(json.dumps(requests,separators=(',',':'))+'\n').encode())
        argv=[str(executable),'reproduce-batch','--inputs',str(output/'batch-inputs.json'),'--schedule',str(output/'batch-schedule.json'),
              '--requests',str(output/'requests.json')]
        if captured['registration'] is not None:
            retain_stream(output,'registration.json',captured['registration']['registration_json'].encode('utf-8'))
            argv+=['--registration',str(output/'registration.json')]
            if schedule['plan']['e09_source'] is not None: argv+=['--registration-evidence-root',str(Path(registration_evidence_root).absolute())]
        stdout,stderr=bounded_command(argv,env=deps['env'],timeout=60,max_stdout=RESPONSE_BYTES,evidence_prefix=output/'replay')
        require(not stderr,'successful compiler replay wrote stderr')
        result=parse_document(stdout.decode('utf-8'));compare_replay(result,captured,schedule,report)
        stage='late_dependencies'
        require(compiler_dependencies(evidence)['fingerprint']==deps['fingerprint'],'compiler dependencies changed')
        require(inventory(root,max_files=max_files,max_bytes=max_bytes,verify_receipts=False)==before,'batch changed during compiler replay')
        registration_guard_for_report(root,report,registration_evidence_root,max_files=max_files,max_bytes=max_bytes)
        require(file_digest(executable,MAX_RUNNER)==deps['fingerprint']['runner_sha256'],'rebuilt executable changed')
        proof.update(status='pass',compiler_source_verified=True,response_sha256=hashlib.sha256(stdout).hexdigest(),
                     plan_jobs=len(result['plan']['jobs']),resolved_requests=len(requests))
    except CompilerMissing as error:
        proof.update(status='unknown',reasons=[str(error)])
    except ERRORS:
        proof.update(status='fail',reasons=['compiler_'+stage+'_invalid'],compiler_source_verified=False)
    names=sorted(p.name for p in output.iterdir())
    require(sum((output/name).stat().st_size for name in names)<=CAPTURE_BYTES and len(names)<=32,'compiler capture byte/member bound')
    proof['artifact_sha256']={name:file_digest(output/name,MAX_RUNNER) for name in names}
    save_document(output/'compiler-replay-provenance.json',proof)
    observation={k:v for k,v in proof.items() if k!='artifact_sha256'}
    observation['proof_sha256']=file_digest(output/'compiler-replay-provenance.json',8<<20)
    return gate(proof['status'],*proof['reasons']),observation


def compiler_guard(evidence,observation):
    require(observation['status']=='pass' and observation['compiler_source_verified'] is True,'unverified compiler capture')
    output=Path(evidence['output']).absolute()
    info=output.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,'unsafe compiler capture directory')
    require(file_digest(output/'compiler-replay-provenance.json',8<<20)==observation['proof_sha256'],'compiler proof changed')
    proof=bounded_document(output/'compiler-replay-provenance.json',8<<20)
    require(proof['status']=='pass' and proof['compiler_fingerprint']==observation['compiler_fingerprint'],'compiler proof mismatch')
    require({p.name for p in output.iterdir()}==set(proof['artifact_sha256'])|{'compiler-replay-provenance.json'},'compiler capture members changed')
    verify_payloads(output,proof)
    require(compiler_dependencies(evidence)['fingerprint']==observation['compiler_fingerprint'],'compiler dependencies changed before publication')


def validate_compiler_options(evidence):
    require(evidence is None or isinstance(evidence,dict) and {'repo','build_root','runner_root','output'}<=evidence.keys()<=
            {'repo','build_root','runner_root','output','go'},'invalid compiler evidence options')


def disjoint_destination(destination,evidence):
    if evidence is None: return
    target=Path(destination).resolve()
    for name in ('build_root','runner_root','output'):
        other=Path(evidence[name]).resolve()
        require(not target.is_relative_to(other) and not other.is_relative_to(target),'destination overlaps compiler evidence')


def compiler_guard_for_report(report,evidence):
    if evidence is not None and report['gates']['compiler_reproduction']['status']=='pass':
        compiler_guard(evidence,report['compiler_reproduction_observation'])


def add_compiler_arguments(parser):
    for name in ('build-root','runner-root','output'): parser.add_argument('--compiler-'+name,type=Path)
    parser.add_argument('--compiler-repo',type=Path,default=Path.cwd())
    parser.add_argument('--compiler-go',default='go')


def compiler_options(args,parser):
    roots=[args.compiler_build_root,args.compiler_runner_root,args.compiler_output]
    if any(root is not None for root in roots):
        if not all(root is not None for root in roots): parser.error('compiler build-root/runner-root/output required together')
        return dict(repo=args.compiler_repo,build_root=roots[0],runner_root=roots[1],output=roots[2],go=args.compiler_go)
    if args.compiler_go!='go' or args.compiler_repo!=Path.cwd(): parser.error('compiler roots required for compiler options')
    return None


def run_source_alignment(report,observation):
    if observation.get('status')!='pass': return gate('unknown','compiler_not_verified')
    commit=observation['compiler_fingerprint']['commit'];known=[];missing=False
    for entry in report['runs'].values():
        binding=(entry.get('verification') or {}).get('observations',{}).get('source_binding',{})
        if binding.get('status')=='pass' and binding.get('source_verified') is True: known.append(binding.get('commit'))
        else: missing=True
    if any(value!=commit for value in known): return gate('fail','compiler_run_source_commit_mismatch')
    return gate('unknown','run_source_binding_missing') if missing or not known else gate('pass')
