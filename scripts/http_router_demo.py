"""Run a small, loopback-only /v1/work demo. No performance estimate."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
RUN_ID = 'http-router-demo'
REPLICAS = ('replica-1', 'replica-2')
LOCAL_HTTP = build_opener(ProxyHandler({}))


def call(url, method='GET', body=None):
    payload = None if body is None else json.dumps(body).encode('utf-8')
    request = Request(url, data=payload, method=method, headers={'Content-Type': 'application/json'})
    with LOCAL_HTTP.open(request, timeout=3) as response:
        return response.read()


def wait_ready(process, url):
    deadline = time.monotonic() + 8
    while process.poll() is None and time.monotonic() < deadline:
        try:
            call(url + '/readyz')
            return
        except URLError:
            time.sleep(.05)
    raise RuntimeError(f'readiness failed at {url}; exit code: {process.poll()}')


@contextmanager
def local_service(output, name, binary, flags):
    with (output / (name + '.jsonl')).open('xb') as events, (output / (name + '.stderr')).open('xb') as stderr:
        child = subprocess.Popen([str(binary), *flags], cwd=ROOT, stdout=events, stderr=stderr)
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


def wait_terminals(path, count):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        rows = [json.loads(line) for line in path.read_bytes().split(b'\n')[:-1]]
        terminals = [row for row in rows if row.get('request_id')]
        if len(terminals) >= count:
            return terminals
        time.sleep(.05)
    raise RuntimeError(f'{path.name}: fewer than {count} complete events')


def demo(output):
    output = output.resolve()
    output.mkdir(parents=True)
    binary_suffix = '.exe' if sys.platform == 'win32' else ''
    binaries = {service: output / (service + binary_suffix) for service in ('router', 'replica')}
    for service, binary in binaries.items():
        subprocess.run(['go', 'build', '-o', str(binary), './cmd/' + service], cwd=ROOT, check=True)

    with ExitStack() as stack:
        listeners = [stack.enter_context(socket.socket()) for _ in range(6)]
        for listener in listeners:
            listener.bind(('127.0.0.1', 0))
        addresses = [f'127.0.0.1:{s.getsockname()[1]}' for s in listeners]
        urls = ['http://' + address for address in addresses]
        router_flags = ['--run-id', RUN_ID, '--policy', 'p2c_lif', '--variant', 'default', '--routing-seed', '1']
        for i, replica in enumerate(REPLICAS):
            data, admin = 2 * i, 2 * i + 1
            listeners[data].close()
            listeners[admin].close()
            child = stack.enter_context(local_service(output, replica, binaries['replica'], [
                '--id', replica, '--run-id', RUN_ID, '--listen', addresses[data], '--admin-listen', addresses[admin],
                '--mean', '25ms', '--short', '25ms', '--long', '25ms', '--workers', '2', '--queue', '16',
            ]))
            wait_ready(child, urls[admin])
            router_flags += ['--replica', f'{replica}={urls[data]}', '--replica-admin', f'{replica}={urls[admin]}']
        listeners[4].close()
        listeners[5].close()
        child = stack.enter_context(local_service(output, 'router', binaries['router'], router_flags + [
            '--listen', addresses[4], '--admin-listen', addresses[5],
        ]))
        wait_ready(child, urls[5])

        def send(index):
            request_id = f'{RUN_ID}:{index}'
            result = json.loads(call(urls[4] + '/v1/work', 'POST', dict(
                schema_version=1, run_id=RUN_ID, request_id=request_id, work_index=index, work_class='short',
            )))
            if result['run_id'] != RUN_ID or result['request_id'] != request_id or result['replica_id'] not in REPLICAS:
                raise RuntimeError('work response identity differs from request')
            return request_id, result['replica_id']

        phases, replies = [], {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            for ordinal, (name, multiplier) in enumerate((('baseline', 1), ('slow', 5), ('restored', 1))):
                # Reuse a fresh event ID for each phase and wait for its ACK before traffic.
                state = dict(run_id=RUN_ID, event_id=name, service_multiplier=multiplier, available=True, fail_probability=0)
                ack = json.loads(call(urls[3] + '/admin/v1/state', 'PUT', state))
                if ack['event_id'] != name or ack['state'] != state:
                    raise RuntimeError('replica state ACK differs from request')
                (output / (name + '-ack.json')).write_text(json.dumps(ack, indent=2) + '\n', encoding='utf-8')
                start = ordinal * 12
                responses = dict(send(start + i) for i in range(2))
                responses.update(pool.map(send, range(start + 2, start + 8)))
                responses.update(pool.map(send, range(start + 8, start + 12)))
                replies.update(responses)
                phases.append(dict(name=name, multiplier=multiplier, assignments=dict(Counter(responses.values())),
                                   requests=list(responses)))

        router_events = wait_terminals(output / 'router.jsonl', len(replies))
        if (len(router_events) != len(replies) or
                {r['request_id']: r['replica_id'] for r in router_events
                 if r['outcome'] == 'success' and r['attempted'] and r['selected_reason'] == 'policy'} != replies):
            raise RuntimeError('router terminals and work responses do not reconcile')
        occupancy_seen = sum(r['n_before'] > 0 for r in router_events)
        if not occupancy_seen:
            raise RuntimeError('concurrent requests did not overlap in router accounting')
        replica_events = []
        for replica in REPLICAS:
            replica_events.extend(wait_terminals(output / (replica + '.jsonl'), sum(r == replica for r in replies.values())))
        if (len(replica_events) != len(replies) or
                {r['request_id']: r['replica_id'] for r in replica_events if r['outcome'] == 'success'} != replies):
            raise RuntimeError('replica terminals and work responses do not reconcile')
        by_id = {r['request_id']: r for r in replica_events}
        for phase in phases:
            if any(replica not in phase['assignments'] for replica in REPLICAS):
                raise RuntimeError(f'{phase["name"]}: requests did not reach both replicas')
            if any(by_id[r]['captured_multiplier'] != (phase['multiplier'] if replies[r] == REPLICAS[1] else 1)
                   for r in phase['requests']):
                raise RuntimeError(f'{phase["name"]}: multiplier not verified in replica events')

    report = dict(kind='http_router_functional_demo', label='NOT PERFORMANCE ESTIMATE', research_results=False,
                  policy='p2c_lif', variant='default', responses_verified=len(replies),
                  selections_with_inflight=occupancy_seen, phases=phases)
    (output / 'demo.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'phases'}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='new directory for local logs and summary')
    args = parser.parse_args()
    try:
        demo(args.output)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'demo: {error}\n')


if __name__ == '__main__':
    main()
