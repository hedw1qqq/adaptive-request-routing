"""Bounded functional checks of the pinned k6 adapter; not research results."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys

ROOT = Path(__file__).resolve().parents[1]
validate_document = None
load_document = json.loads


def arrival_accounting(summary, *, backpressure=False):
    planned, actual, dropped = (summary[key] for key in ('planned', 'actual', 'dropped_iterations'))
    assert all(isinstance(value, int) and not isinstance(value, bool) and value >= 0
               for value in (planned, actual, dropped))
    gap = planned - actual - dropped
    if backpressure:
        # Pinned k6 may return on regDurationDone before processing remaining
        # scheduled arrivals (executor/ramping_arrival_rate.go). An intentionally
        # stalled observer fixture therefore cannot promise a one-arrival gap.
        assert gap >= 0, ('backpressure observed counts exceed plan', planned, actual, dropped)
    else:
        assert abs(gap) <= 1, ('arrival boundary discrepancy', planned, actual, dropped)
    return dict(schema_version=1, kind='functional_generator_arrival_accounting',
                planned=planned, actual=actual, dropped_iterations=dropped,
                unaccounted_planned=gap, within_one_boundary_arrival=abs(gap) <= 1,
                observer_backpressure_fixture=backpressure, research_results=False)


def run_case(binary, root, name, mode, rate=20, vus=8, delay=0, deadline=500, stall=False):
    case = root / name
    case.mkdir()
    calls = []
    call_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass

        def do_GET(self):
            with call_lock:
                calls.append('unexpected_redirect_get')
            self.send_error(500)

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            with call_lock:
                calls.append(request['request_id'])
            time.sleep(delay)
            if mode == 'reset':
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            reply = dict(schema_version=1, run_id=request['run_id'], request_id=request['request_id'], replica_id='a', result='x' * 256)
            status = 200
            if mode == 'invalid':
                reply['request_id'] = 'wrong_id'
            elif mode in ('queue', 'contradictory'):
                status = 503 if mode == 'queue' else 418
                reply = dict(schema_version=1, request_id=request['request_id'], replica_id='a', error_code='queue_full')
            elif mode == 'redirect':
                status = 302
            payload = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            if mode == 'redirect':
                self.send_header('Location', '/v1/work')
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass  # controlled client deadline

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    plan = json.loads((ROOT / 'load/functional-plan.json').read_text('utf-8'))
    plan.update(endpoint=f'http://127.0.0.1:{server.server_port}/v1/work', start_rate_rps=rate,
                stages=[dict(duration_ms=1200, target_rate_rps=rate)], preallocated_vus=vus,
                max_vus=vus, client_deadline_ms=deadline)
    plan_path = case / 'load-plan.json'
    plan_path.write_text(json.dumps(plan), 'utf-8')
    if validate_document:
        validate_document('load-plan', plan)
    args = [str(binary), 'run', '--quiet', '--no-usage-report', '--new-machine-readable-summary=false',
            '--log-format=json', '--log-output=stdout', '--env', f'ARR_LOAD_PLAN={plan_path}',
            str(ROOT / 'load/workload.mjs')]
    try:
        if stall:
            # Intentionally stop consuming the stdout pipe. This is a bounded
            # observer backpressure fixture, never a throughput benchmark.
            p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                time.sleep(1)
                out, err = p.communicate(timeout=10)
            except BaseException:
                p.kill()
                p.communicate()
                raise
            code = p.returncode
        else:
            p = subprocess.run(args, capture_output=True, timeout=10, check=False)
            out, err, code = p.stdout, p.stderr, p.returncode
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    (case / 'k6.stdout').write_bytes(out)
    (case / 'k6.stderr').write_bytes(err)
    assert code == 0, (name, code, err.decode(errors='replace'))
    events, summaries, anchors = [], [], []
    for line in out.decode().splitlines():
        if line.startswith('ARR_SUMMARY '):
            summaries.append(load_document(line[len('ARR_SUMMARY '):]))
        elif line.startswith('{'):
            record = load_document(line)
            msg = record.get('msg', '')
            if msg.startswith('ARR_EVENT '):
                events.append(load_document(msg[len('ARR_EVENT '):]))
            if msg.startswith('ARR_ANCHOR '):
                assert record.get('source') == 'console'
                anchors.append(load_document(msg[len('ARR_ANCHOR '):]))
            assert record.get('level') != 'error', record
    assert len(summaries) == 1, (name, out)
    assert len(anchors) == 1 and anchors[0]['run_id'] == plan['run_id'] and anchors[0]['clock_probes'] == [], (name, anchors)
    summary = summaries[0]
    # Retain parsed evidence even when a later accounting assertion fails.
    (case / 'client-events.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in events), 'utf-8')
    (case / 'generator-summary.json').write_text(json.dumps(summary, indent=2), 'utf-8')
    if validate_document:
        validate_document('generator-summary', summary)
        validate_document('producer-anchor', anchors[0])
        for event in events:
            validate_document('client-event', event)
    expected = {'success': 'success', 'invalid': 'invalid_response', 'queue': 'queue_full',
                'redirect': 'invalid_response', 'reset': 'transport_error', 'contradictory': 'invalid_response'}
    if name == 'deadline':
        expected['success'] = 'deadline'
    assert events and all(e['outcome'] == expected[mode] for e in events), (name, events)
    assert summary['actual'] == summary['terminal'] == summary['iterations'] == len(events)
    assert len(calls) == len(set(calls)) == len(events), (name, 'physical duplicate/missing call', calls)
    assert len({e['request_id'] for e in events}) == len(events)
    assert all(e['work_index'] >= 0 and e['request_id'] == f"{plan['run_id']}:{e['work_index']}" for e in events)
    if name in ('drops', 'backpressure'):
        assert summary['dropped_iterations'] > 0, (name, 'expected controlled VU exhaustion')
    elif name == 'success':
        assert summary['dropped_iterations'] == 0 and len(events) >= 20
        assert all(e['native_http_duration_ms'] is not None for e in events)
    accounting = arrival_accounting(summary, backpressure=stall)
    (case / 'arrival-accounting.json').write_text(json.dumps(dict(accounting, run_id=summary['run_id']), indent=2), 'utf-8')
    print(name, 'functional pass', 'events=', len(events), 'drops=', summary['dropped_iterations'],
          'unaccounted_planned=', accounting['unaccounted_planned'], 'research_results=false')


def main():
    global load_document, validate_document
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--k6', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--skip-schema-validation', action='store_true',
                        help='functional-only local check; validate saved artifacts separately')
    args = parser.parse_args()
    if not args.skip_schema_validation:
        sys.path.insert(0, str(ROOT))
        from scripts.validate_contracts import load_document, validate_document
    version = subprocess.run([str(args.k6.resolve()), 'version'], check=True, capture_output=True, text=True).stdout
    if 'k6 v2.3.0 ' not in version:
        raise ValueError('pinned k6 v2.3.0 required')
    args.output.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix='t13-synthetic_test_fixture-', dir=args.output.resolve()))
    for mode in ('success', 'invalid', 'queue', 'redirect', 'reset', 'contradictory'):
        run_case(args.k6.resolve(), root, mode, mode)
    run_case(args.k6.resolve(), root, 'deadline', 'success', delay=.15, deadline=50)
    run_case(args.k6.resolve(), root, 'drops', 'success', rate=100, vus=1, delay=.1)
    run_case(args.k6.resolve(), root, 'backpressure', 'success', rate=1000, vus=2, stall=True)
    print('artifact_root:', root, 'research_results:false; native_error_bound:unverified;',
          'schema_validation:', bool(validate_document))


if __name__ == '__main__':
    main()
