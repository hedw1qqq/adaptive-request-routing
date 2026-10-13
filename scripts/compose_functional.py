"""Bounded, owned Compose functional check; never a scientific experiment runner."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import urlopen
import uuid

from scripts.validate_contracts import load_document, validate_document
from scripts.replica_observation import audit_replica_stream
from scripts.runtime_observation import audit_runtime_observation

ROOT = Path(__file__).resolve().parents[1]
APPS = ['router', 'replica-1', 'replica-2', 'replica-3', 'replica-4']
CAPTURED_ENVIRONMENT = (
    'ARR_ARTIFACT_DIR', 'ARR_BUILD_ID', 'ARR_RUN_ID', 'ARR_POLICY', 'ARR_VARIANT',
    'ARR_GO_IMAGE', 'ARR_RUNTIME_IMAGE', 'ARR_PROMETHEUS_IMAGE', 'ARR_GRAFANA_IMAGE',
    'ARR_K6_IMAGE', 'ARR_APP_UID', 'ARR_APP_GID',
    *(f'ARR_REPLICA_{i}_ADMIN_PORT' for i in range(1, 5)))


def captured_environment(env):
    return {key: env[key] for key in CAPTURED_ENVIRONMENT if key in env}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_project(project):
    require(re.fullmatch(r'arr-functional-[0-9a-f]{12}', project) is not None, 'not an owned functional project')


def validate_owned_containers(project, containers):
    validate_project(project)
    for container in containers:
        require(container.get('Id') and container.get('Config', {}).get('Labels', {}).get('com.docker.compose.project') == project,
                'container project ownership mismatch')


def parse_generator_output(data):
    events, summaries = [], []
    for line in data.decode('utf-8').splitlines():
        if line.startswith('ARR_SUMMARY '):
            summaries.append(load_document(line[len('ARR_SUMMARY '):]))
        elif line.startswith('{'):
            record = load_document(line)
            require(record.get('level') != 'error', 'k6 script/observation error')
            message = record.get('msg', '')
            if message.startswith('ARR_EVENT '):
                events.append(load_document(message[len('ARR_EVENT '):]))
    require(len(summaries) == 1, 'missing/duplicate generator summary')
    return events, summaries[0]


def reconcile(clients, routers, replicas, summary):
    def index(events):
        result = {e['request_id']: e for e in events}
        require(len(result) == len(events), 'duplicate request terminal')
        return result
    c, r, p = index(clients), index(routers), index(replicas)
    require(c and c.keys() == r.keys() == p.keys(), 'missing/extra physical or router terminal')
    require(summary['actual'] == summary['terminal'] == summary['iterations'] == len(c), 'generator counters differ')
    require(summary['dropped_iterations'] == 0, 'functional fixture generator drops')
    for key in c:
        require(all(e[key]['outcome'] == 'success' for e in (c, r, p)), 'unexpected functional outcome')
        require(c[key]['replica_id'] == r[key]['replica_id'] == p[key]['replica_id'], 'replica identity differs')


def command(args, env=None, timeout=120):
    result = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(f'{args[0:3]} exit {result.returncode}: {result.stderr.decode(errors="replace")}')
    return result


def write_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


def control_fixture(base, env, directory, project, run_id):
    containers = inspect_project(project)
    bindings = []
    for service in APPS[1:]:
        matches = [c for c in containers if c['Config']['Labels'].get('com.docker.compose.service') == service]
        require(len(matches) == 1, 'ambiguous/missing replica container')
        binding = command(base + ['port', service, '9081'], env).stdout.decode().strip()
        require(re.fullmatch(r'127\.0\.0\.1:\d+', binding), 'admin origin must be unique loopback binding')
        bindings.append(dict(target=service, service=service, container_id=matches[0]['Id'],
                             admin_origin='http://' + binding, admin_port=9081))
    context = command(['docker', 'context', 'show']).stdout.decode().strip()
    path = directory / 'control-input.json'
    write_json(path, dict(schema_version=1, protocol_version=2, synthetic_fixture=True, research_results=False,
                         docker=dict(context=context, project=project, run_id=run_id, bindings=bindings,
                                     command_timeout_ns=5_000_000_000)))
    control_env = env.copy()
    control_env['ARR_DOCKER_BINDING_FILE'] = str(path.resolve())
    checked = subprocess.run(['go', 'test', './internal/experiment', '-run', '^TestOwnedDockerLive$', '-count=1', '-v'],
                             cwd=ROOT, env=control_env, capture_output=True, timeout=150, check=False)
    (directory / 'control-check.stdout').write_bytes(checked.stdout)
    (directory / 'control-check.stderr').write_bytes(checked.stderr)
    require(checked.returncode == 0,
            f'owned control check failed; diagnostic files: {directory}\n'
            f'go test stdout tail:\n{checked.stdout[-8192:].decode(errors="replace")}\n'
            f'go test stderr tail:\n{checked.stderr[-8192:].decode(errors="replace")}')
    events = [validate_document('timeline', load_document(line))
              for line in (directory / 'control-timeline.jsonl').read_text('utf-8').splitlines()]
    require(len(events) == 8 and all(e['outcome'] == 'applied' and e['anchor_uncertainty_ns'] is None for e in events),
            'control timeline count/application mismatch')
    report = load_document((directory / 'control-process-report.json').read_text('utf-8'))
    require(report['schema_version'] == 1 and report['protocol_version'] == 2
            and report['kind'] == 'synthetic_owned_process_fixture' and report['research_results'] is False
            and report['h1_eligible'] is False and report['h2_eligible'] is False and report['readiness_verified'],
            'control fixture cannot declare scientific eligibility')
    require(report['command_timeout_ns'] == 5_000_000_000 and report['process_timeout_ns'] == 40_000_000_000,
            'control fixture budgets differ')
    require([s['running'] for s in report['transitions']] == [False, True], 'missing physical stop/start')
    require(report['before']['container_id'] == report['transitions'][1]['container_id']
            and report['before']['started_utc'] != report['transitions'][1]['started_utc'], 'invalid restart identity')
    require(len(report['boots']) == 2 and report['boots'][0]['boot_id'] != report['boots'][1]['boot_id'], 'raw boot identity did not change')
    for boot in report['boots']:
        validate_document('replica-lifecycle', boot)
        require(boot['phase'] == 'boot' and boot['run_id'] == run_id and boot['replica_id'] == 'replica-4', 'foreign raw boot')


def get_json(url):
    with urlopen(url, timeout=3) as response:
        return load_document(response.read().decode('utf-8'))


def capture_runtime(base,env,directory,project,run_id,phase):
    rows=[]
    def selected():
        apps=[c for c in inspect_project(project) if c['Config']['Labels'].get('com.docker.compose.service') in APPS]
        require(len(apps)==len(APPS) and {c['Config']['Labels']['com.docker.compose.service'] for c in apps}==set(APPS),'ambiguous runtime containers')
        require(all(c['State']['Running'] is True and c['State']['Status']=='running' and c['Config']['Labels'].get('com.docker.compose.oneoff')=='False' for c in apps),'runtime running regular containers required')
        return {c['Config']['Labels']['com.docker.compose.service']:c for c in apps}
    apps=selected()
    for service in APPS:
        container=apps[service]
        port='9080' if service=='router' else '9081'
        bindings=container['NetworkSettings']['Ports'][port+'/tcp']
        require(isinstance(bindings,list) and len(bindings)==1 and bindings[0]['HostIp']=='127.0.0.1' and
                re.fullmatch(r'[0-9]{1,5}',bindings[0]['HostPort']) and 1<=int(bindings[0]['HostPort'])<=65535,'runtime owned loopback binding required')
        binding='127.0.0.1:'+bindings[0]['HostPort']
        value=get_json('http://'+binding+'/admin/v1/runtime')
        write_json(directory/('runtime-'+phase+'-'+service+'.json'),value)
        boot=None if service=='router' else get_json('http://'+binding+'/admin/v1/boot')['boot_id']
        audit=audit_runtime_observation(value,run_id,service,boot)
        require(value['goos']=='linux' and value['goarch']=='amd64' and value['cgroup_version'] in ('v1','v2'),'actual Linux cgroup fixture required')
        require(value['cgroup_memory_limit_bytes']==container['HostConfig']['Memory'] and value['process_allowed_cpus'] is not None
                and value['cgroup_effective_cpus'] is not None,'actual kernel limits/affinity missing or mismatched')
        expected=[v.split('=',1)[1] for v in container['Config']['Env'] if v.startswith('GOMAXPROCS=')]
        require(expected==[str(value['gomaxprocs'])],'actual runtime GOMAXPROCS mismatch')
        rows.append(dict(container_id=container['Id'],image_id=container['Image'],started_utc=container['State']['StartedAt'],observation=value,audit=audit))
    after=selected()
    require(all(apps[s]['Id']==after[s]['Id'] and apps[s]['Image']==after[s]['Image'] and
                apps[s]['State']['StartedAt']==after[s]['State']['StartedAt'] and apps[s]['NetworkSettings']['Ports']==after[s]['NetworkSettings']['Ports'] for s in APPS),'runtime ownership/generation changed during capture')
    require({r['observation']['component'] for r in rows}==set(APPS),'runtime service set mismatch')
    write_json(directory/('runtime-'+phase+'.json'),rows)
    return {r['observation']['component']:r['observation'] for r in rows}


def wait_http(url, timeout=60):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, ValueError) as error:
            last = error
        time.sleep(.2)
    raise TimeoutError(f'readiness {url}: {last}')


def inspect_project(project):
    validate_project(project)
    ids = command(['docker', 'ps', '-aq', '--filter', f'label=com.docker.compose.project={project}']).stdout.decode().split()
    containers = get_inspect(ids) if ids else []
    validate_owned_containers(project, containers)
    return containers


def get_inspect(ids):
    return load_document(command(['docker', 'inspect', *ids]).stdout.decode())


def compose_args(project):
    validate_project(project)
    return ['docker', 'compose', '-p', project, '-f', str(ROOT / 'compose.functional.yml'), '--profile', 'load']


def cleanup(project, env):
    containers = inspect_project(project)  # Reject foreign/missing labels before any mutation.
    # Compose down does not remove run's oneoff container. Remove only our
    # explicitly identified generator, after captured logs, before its network.
    for container in containers:
        labels = container['Config']['Labels']
        require(labels.get('com.docker.compose.service') in APPS + ['prometheus', 'grafana', 'generator'], 'unknown service in owned project')
        if labels.get('com.docker.compose.oneoff') == 'True':
            require(labels.get('com.docker.compose.service') == 'generator', 'unknown oneoff in owned project')
    for container in containers:
        if container['Config']['Labels'].get('com.docker.compose.oneoff') == 'True':
            if container['State']['Status'] != 'exited':
                command(['docker', 'stop', '--time', '10', container['Id']])
            command(['docker', 'rm', container['Id']])
    command(compose_args(project) + ['down', '--timeout', '10'], env)
    require(not inspect_project(project), 'owned containers remain after cleanup')


def image_environment():
    lock = load_document((ROOT / 'infra/images.lock.json').read_text('utf-8'))
    require(lock['platform'] == 'linux/amd64', 'unsupported functional image platform')
    keys = {'builder': 'ARR_GO_IMAGE', 'runtime': 'ARR_RUNTIME_IMAGE', 'prometheus': 'ARR_PROMETHEUS_IMAGE',
            'grafana': 'ARR_GRAFANA_IMAGE', 'k6': 'ARR_K6_IMAGE'}
    env = os.environ.copy()
    # Preserve nonroot execution and readable exclusive files on Linux binds.
    # Docker Desktop Windows bind permissions use the user's host ACL instead.
    env['ARR_APP_UID'] = str(os.getuid() if hasattr(os, 'getuid') and os.getuid() > 0 else 65532)
    env['ARR_APP_GID'] = str(os.getgid() if hasattr(os, 'getgid') else 65532)
    for key, variable in keys.items():
        image = lock['images'][key]['reference']
        require(re.fullmatch(r'[a-z0-9./_-]+@sha256:[0-9a-f]{64}', image) is not None, 'image must be digest pinned')
        env[variable] = image
    return env, lock


def run_fixture(args):
    token = uuid.uuid4().hex[:12]
    project, run_id = 'arr-functional-' + token, 'functional_' + token
    directory = ROOT / 'tmp' / project
    directory.mkdir(parents=True, mode=0o777, exist_ok=False)
    directory.chmod(0o777)  # Nonroot Linux container bind write; Windows uses host ACLs.
    env, images = image_environment()
    env.update(ARR_ARTIFACT_DIR=str(directory), ARR_BUILD_ID='fixture', ARR_RUN_ID=run_id,
               ARR_POLICY=args.policy, ARR_VARIANT=args.variant)
    owner = {'kind': 'synthetic_compose_fixture', 'research_results': False, 'project': project, 'run_id': run_id,
             'environment': captured_environment(env), 'images': images}
    plan = load_document((ROOT / 'load/functional-plan.json').read_text('utf-8'))
    plan.update(run_id=run_id, endpoint='http://router:8080/v1/work', workload_seed='1001',
                start_rate_rps=30, stages=[{'duration_ms': 3000, 'target_rate_rps': 30}],
                preallocated_vus=8, max_vus=8, client_deadline_ms=2500, graceful_stop_ms=5000)
    validate_document('load-plan', plan)
    write_json(directory / 'load-plan.json', plan)
    base = compose_args(project)
    success, keep = False, False
    reserved_ports = []
    try:
        if args.control_check:
            # Hold four exclusive host sockets through build; release just
            # before Docker binds the explicit ports. A bind race fails the run.
            for i in range(1, 5):
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                reserved_ports.append(listener)
                listener.bind(('127.0.0.1', 0))
                listener.listen(1)
                env[f'ARR_REPLICA_{i}_ADMIN_PORT'] = str(listener.getsockname()[1])
        owner['environment'] = captured_environment(env)
        write_json(directory / 'owner.json', owner)
        config = command(base + ['config', '--format', 'json'], env)
        (directory / 'compose-resolved.json').write_bytes(config.stdout)
        if not args.no_build:
            build = command(base + ['build', 'router'], env, timeout=600)
            (directory / 'build.stdout').write_bytes(build.stdout)
            (directory / 'build.stderr').write_bytes(build.stderr)
        # The fresh name must be unused, including stopped resources.
        require(not inspect_project(project), 'project already exists')
        for listener in reserved_ports:
            listener.close()
        reserved_ports.clear()
        command(base + ['up', '-d', '--no-build', *APPS, 'prometheus', 'grafana'], env, timeout=180)
        urls = {}
        for service, port in [('router', 8080), ('router-admin', 9080), ('prometheus', 9090), ('grafana', 3000)]:
            name = 'router' if service == 'router-admin' else service
            binding = command(base + ['port', name, str(port)], env).stdout.decode().strip()
            require(re.fullmatch(r'127\.0\.0\.1:\d+', binding) is not None, 'non-loopback/ambiguous binding')
            urls[service] = 'http://' + binding
        for service, endpoint in [('router-admin', '/readyz'), ('prometheus', '/-/ready'), ('grafana', '/api/health')]:
            wait_http(urls[service] + endpoint)
        # Prometheus target health is an additional readiness check for every replica.
        end = time.monotonic() + 60
        while True:
            targets = get_json(urls['prometheus'] + '/api/v1/targets')['data']['activeTargets']
            if len(targets) == 5 and all(t['health'] == 'up' for t in targets):
                break
            require(time.monotonic() < end, 'Prometheus five-target readiness timeout')
            time.sleep(.3)
        if args.control_check:
            runtime_before=capture_runtime(base,env,directory,project,run_id,'before-restart')
            control_fixture(base, env, directory, project, run_id)
            runtime_restarted=capture_runtime(base,env,directory,project,run_id,'after-restart')
            require(runtime_before['replica-4']['boot_id']!=runtime_restarted['replica-4']['boot_id'],'runtime physical boot did not change after restart')
        else:
            runtime_restarted=capture_runtime(base,env,directory,project,run_id,'before-traffic')
        generated = command(base + ['run', '--no-deps', '--name', project + '-generator', 'generator'], env, timeout=30)
        (directory / 'k6.stdout').write_bytes(generated.stdout)
        (directory / 'k6.stderr').write_bytes(generated.stderr)
        clients, summary = parse_generator_output(generated.stdout)
        for client in clients:
            validate_document('client-event', client)
        validate_document('generator-summary', summary)
        write_json(directory / 'generator-summary.json', summary)
        (directory / 'client-events.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in clients), 'utf-8')
        require(len(clients) >= 60, 'too few functional terminals')
        runtime_after=capture_runtime(base,env,directory,project,run_id,'after-traffic')
        for service in APPS:
            a,b=runtime_restarted[service],runtime_after[service]
            require(a['boot_id']==b['boot_id'],'unexpected app boot changed')
            if a['process_cpu_seconds'] is not None and b['process_cpu_seconds'] is not None:
                require(b['process_cpu_seconds']>=a['process_cpu_seconds'],'same-boot cumulative process CPU regressed')
        # Allow two scrapes after traffic before apps stop. No measurement claim.
        time.sleep(2.2)
        request_query = urlencode({'query': 'sum(arr_requests_total{component="router",outcome="success"})'})
        samples = get_json(urls['prometheus'] + '/api/v1/query?' + request_query)
        require(samples['data']['result'] and float(samples['data']['result'][0]['value'][1]) == len(clients), 'router Prometheus terminal count differs')
        write_json(directory / 'prometheus-targets.json', targets)
        write_json(directory / 'prometheus-samples.json', samples)
        dashboard_url = urls['grafana'] + '/api/dashboards/uid/arr-diagnostics'
        wait_http(dashboard_url)
        dashboard = get_json(dashboard_url)
        require(len(dashboard['dashboard']['panels']) == 11, 'Grafana imported panel count differs')
        write_json(directory / 'grafana-dashboard.json', dashboard)
        # Stop admission first; existing requests are already terminal, then drain replicas.
        command(base + ['stop', '--timeout', '10', 'router'], env)
        command(base + ['stop', '--timeout', '10', *APPS[1:]], env)
        containers = inspect_project(project)
        routers, replicas, observations = [], [], []
        for container in containers:
            service = container['Config']['Labels'].get('com.docker.compose.service')
            if service not in APPS:
                continue
            require(container['State']['Status'] == 'exited' and container['State']['ExitCode'] == 0, 'Go app failed drain/observation')
            logs = command(['docker', 'logs', container['Id']])
            (directory / f'{service}.stdout').write_bytes(logs.stdout)
            (directory / f'{service}.stderr').write_bytes(logs.stderr)
            events = [load_document(line) for line in logs.stdout.decode().splitlines() if line.strip()]
            if service != 'router':
                observation = audit_replica_stream(events, run_id, service)
                incomplete = [b for b in observation['boots'] if not b['physical_complete']]
                if incomplete:
                    require(args.control_check and service == 'replica-4', 'unexpected unclosed physical stream')
                    control_report = load_document((directory / 'control-process-report.json').read_text('utf-8'))
                    require(len(incomplete) == 1 and incomplete[0]['boot_id'] == control_report['boots'][0]['boot_id']
                            and incomplete[0]['terminal_events_observed'] == 0 and incomplete[0]['reasons'] == ['missing_shutdown'],
                            'unexpected observation loss beyond known pre-traffic stop')
                require(observation['boots'][-1]['physical_complete'], 'current replica did not drain complete raw')
                observations.append(observation)
                events = [row for row in events if row.get('kind') != 'replica_lifecycle']
            schema = 'router-event' if service == 'router' else 'replica-event'
            for event in events:
                validate_document(schema, event)
            (routers if service == 'router' else replicas).extend(events)
            require('dropped=0 write_errors=0' in logs.stderr.decode(), 'missing zero-loss drain evidence')
        reconcile(clients, routers, replicas, summary)
        write_json(directory / 'replica-observation-audit.json', observations)
        require({e['replica_id'] for e in replicas} == set(APPS[1:]), 'four-replica coverage missing')
        for file, schema in [('policy-traces.jsonl', 'policy-trace'), ('health-events.jsonl', 'health-event')]:
            for line in (directory / file).read_text('utf-8').splitlines():
                validate_document(schema, load_document(line))
        report = {'kind': 'synthetic_compose_fixture', 'research_results': False, 'project': project,
                  'status': 'functional_pass', 'client_terminals': len(clients), 'router_terminals': len(routers),
                  'replica_terminals': len(replicas), 'urls': urls, 'grafana_panels': 11,
                  'native_error_bound_ns': None, 'h2_eligible': False, 'ui_rendering': 'pending'}
        report['physical_complete'] = all(o['physical_complete'] for o in observations)
        report['boot_domains_verified'] = True
        write_json(directory / 'functional-report.json', report)
        success, keep = True, args.keep
        print(json.dumps({'artifacts': str(directory), 'project': project, 'urls': urls, 'functional_pass': True, 'kept': keep}))
    except BaseException as error:
        write_json(directory / 'functional-failure.json', {'research_results': False, 'error': str(error), 'project': project})
        # Preserve best-effort diagnostics before cleanup, including startup failure.
        for container in inspect_project(project):
            logs = command(['docker', 'logs', container['Id']])
            service = container['Config']['Labels'].get('com.docker.compose.service', container['Id'][:12])
            (directory / f'failed-{service}.stdout').write_bytes(logs.stdout)
            (directory / f'failed-{service}.stderr').write_bytes(logs.stderr)
        raise
    finally:
        for listener in reserved_ports:
            listener.close()
        if not (success and keep):
            cleanup(project, env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', default='p2c_dae', choices=['round_robin', 'random', 'least_inflight', 'p2c_lif', 'p2c_ewma', 'p2c_peak_ewma', 'p2c_dae'])
    parser.add_argument('--variant', default='default', choices=['default', 'no_age', 'single', 'no_explore', 'with_age'])
    parser.add_argument('--no-build', action='store_true')
    parser.add_argument('--control-check', action='store_true', help='real owned stop/start before traffic; requires pinned host Go')
    parser.add_argument('--keep', action='store_true', help='keep only Prometheus/Grafana for UI verification; then use --cleanup')
    parser.add_argument('--cleanup', type=Path, help='owned artifact directory containing owner.json')
    args = parser.parse_args()
    if args.cleanup:
        directory = args.cleanup.resolve()
        require(directory.parent == (ROOT / 'tmp').resolve(), 'cleanup artifacts must be immediate child of workspace/tmp')
        owner = load_document((directory / 'owner.json').read_text('utf-8'))
        require(owner['research_results'] is False and owner['kind'] == 'synthetic_compose_fixture' and directory.name == owner['project'], 'invalid ownership record')
        env = os.environ.copy()
        env.update(owner['environment'])
        cleanup(owner['project'], env)
        print('owned project removed; artifacts preserved:', directory)
    else:
        run_fixture(args)


if __name__ == '__main__':
    main()
