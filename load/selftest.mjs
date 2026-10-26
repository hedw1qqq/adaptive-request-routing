// Runs unchanged under Node (optional) and the pinned k6 runtime (required).
import { parseStrictJSON, validatePlan, buildOptions, plannedIterations, mix64,
  workIdentity, nativeTiming, clientEvent, monotonicClientEvent, clientObservationFailure, summarize, producerAnchor, validateClockEndpoint, clockProbeAck, clockProbeHeaders } from './core.mjs';
import { CLOCK_SOURCE, monotonicIdentity, monotonicAnchor, monotonicSummary, monotonicFailure } from './monotonic-core.mjs';
import { monotonicProbeRequest, monotonicProbeAck, boundMonotonicAnchor, validateMonotonicClockEndpoint } from './monotonic-bound-core.mjs';
import { validateEqualTargets, equalTarget } from './equal-direct-core.mjs';

export const options = { vus: 1, iterations: 1 };

export function runSelfTests() {
  let checks = 0;
  function equal(actual, expected) {
    checks++;
    if (JSON.stringify(actual) !== JSON.stringify(expected)) {
      throw new Error(`fixture mismatch ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`);
    }
  }
  function rejects(f) {
    checks++;
    try { f(); } catch (_) { return; }
    throw new Error('invalid fixture accepted');
  }
  const mapping = { kind: 'four_equal_direct_targets', targets: [1, 2, 3, 4].map(i => ({
    replica_id: `replica-${i}`, endpoint: `http://replica-${i}:8080/v1/work` })) };
  const targets = validateEqualTargets(mapping);
  for (let i = 0; i < 12; i++) equal(equalTarget(targets, i).replica_id, `replica-${i % 4 + 1}`);
  for (const index of [-1, .5, NaN, Number.MAX_SAFE_INTEGER + 1]) rejects(() => equalTarget(targets, index));
  rejects(() => validateEqualTargets({ ...mapping, extra: true }));
  rejects(() => validateEqualTargets({ ...mapping, targets: mapping.targets.slice(1) }));
  rejects(() => validateEqualTargets({ ...mapping, targets: [...mapping.targets].reverse() }));
  rejects(() => validateEqualTargets({ ...mapping, targets: mapping.targets.map(t => ({ ...t, endpoint: 'http://router:8080/v1/work' })) }));
  const p = { schema_version: 1, protocol_version: 2, run_id: 'synthetic_test_fixture',
    endpoint: 'http://127.0.0.1:8080/v1/work', workload_seed: '1001',
    profile: 'delay', response_bytes: 2, long_fraction: .05, index_offset: 0,
    start_rate_rps: 10, stages: [{ duration_ms: 1000, target_rate_rps: 10 }],
    preallocated_vus: 4, max_vus: 4, client_deadline_ms: 2500, graceful_stop_ms: 5000 };
  equal(validatePlan(p), p);
  const failedRequest = { run_id: p.run_id, request_id: `${p.run_id}:7`, work_index: 7 };
  for (const [before, after, origin] of [[1010, 1009, 1000], [999, 1001, 1000]]) {
    const diagnostic = clientObservationFailure(failedRequest, before, after, origin, new Error('invalid/backward client clock'));
    equal(diagnostic, { kind: 'client_observation_failure', run_id: p.run_id,
      request_id: `${p.run_id}:7`, work_index: 7, before_unix_ms: before,
      after_unix_ms: after, scenario_start_unix_ms: origin, reason: 'Error: invalid/backward client clock' });
    equal(Object.prototype.hasOwnProperty.call(diagnostic, 'duration_ns'), false);
    rejects(() => clientEvent(p, failedRequest, {}, before, after, origin));
  }
  const probes = [0, 1, 2].map(i => ({ probe_id: `p${i}`, sent_unix_ms: 1000 + i * 2, received_unix_ms: 1002 + i * 2 }));
  equal(producerAnchor(p, 'work', 0, 1010, 1011, probes), {
    schema_version: 1, protocol_version: 2, kind: 'producer_anchor', run_id: p.run_id,
    scenario: 'work', iteration_index: 0, scenario_start_unix_ms: 1010, observed_unix_ms: 1011, clock_probes: probes });
  equal(producerAnchor(p, 'work', 0, 1010, 1011, []).clock_probes, []);
  rejects(() => producerAnchor(p, 'other', 0, 1010, 1011, probes));
  rejects(() => producerAnchor(p, 'work', 1, 1010, 1011, probes));
  rejects(() => producerAnchor(p, 'work', 0, 1010, 1009, probes));
  rejects(() => producerAnchor(p, 'work', 0, 1010, Number.MAX_SAFE_INTEGER, probes));
  rejects(() => producerAnchor(p, 'work', 0, 1005, 1011, probes));
  rejects(() => producerAnchor(p, 'work', 0, 1010, 1011, [probes[0]]));
  rejects(() => producerAnchor(p, 'work', 0, 1010, 1011, [probes[0], probes[0], probes[2]]));
  rejects(() => producerAnchor(p, 'work', 0, 1010, 1011, [{ ...probes[0], extra: 1 }, ...probes.slice(1)]));
  equal(validateClockEndpoint('http://127.0.0.1:1234/clock/v1/probe'), 'http://127.0.0.1:1234/clock/v1/probe');
  equal(clockProbeHeaders(undefined), { 'Content-Type': 'application/json' });
  equal(clockProbeHeaders('ab'.repeat(32)), { 'Content-Type': 'application/json', Authorization: `Bearer ${'ab'.repeat(32)}` });
  for (const token of ['', null, 42, 'secret', 'a'.repeat(63), `${'a'.repeat(63)}\n`]) rejects(() => clockProbeHeaders(token));
  for (const url of ['https://x/clock/v1/probe', 'http://u:p@x/clock/v1/probe', 'http://x/clock/v1/probe?secret=1', 'http://x/clock/v1/probe#x', 'http://x/wrong']) rejects(() => validateClockEndpoint(url));
  const probeRequest = { schema_version: 1, protocol_version: 2, run_id: p.run_id, probe_id: 'p0', sent_unix_ms: 1000 };
  const ack = { ...probeRequest, acknowledged: true };
  equal(clockProbeAck(probeRequest, { status: 200, body: JSON.stringify(ack) }, 1002), probes[0]);
  rejects(() => clockProbeAck(probeRequest, { status: 409, body: JSON.stringify(ack) }, 1002));
  rejects(() => clockProbeAck(probeRequest, { status: 200, body: JSON.stringify({ ...ack, run_id: 'foreign' }) }, 1002));
  rejects(() => clockProbeAck(probeRequest, { status: 200, body: JSON.stringify({ ...ack, acknowledged: false }) }, 1002));
  rejects(() => clockProbeAck(probeRequest, { status: 200, body: JSON.stringify(ack) }, 999));
  rejects(() => validatePlan({ ...p, unknown: 1 }));
  rejects(() => validatePlan({ ...p, workload_seed: '18446744073709551616' }));
  rejects(() => validatePlan({ ...p, max_vus: 5 }));
  rejects(() => validatePlan({ ...p, endpoint: 'https://example.com/v1/work' }));
  rejects(() => validatePlan({ ...p, stages: [{ duration_ms: 0, target_rate_rps: 10 }] }));
  rejects(() => validatePlan({ ...p, index_offset: Number.MAX_SAFE_INTEGER }));
  rejects(() => parseStrictJSON('{"a":1,"a":2}'));
  rejects(() => parseStrictJSON('{"a":{"b":1,"b":2}}'));
  equal(parseStrictJSON('{"a":[{"b":"quote\\\""},null]}'), { a: [{ b: 'quote"' }, null] });
  equal(mix64(0n).toString(16), 'e220a8397b1dcdaf');
  equal(mix64(1n).toString(16), '910a2dec89025cc1');
  equal(mix64(18446744073709551615n).toString(16), 'e4d971771b652c20');
  equal(workIdentity(p, 7).request_id, 'synthetic_test_fixture:7');
  equal(workIdentity({ ...p, index_offset: 100 }, 7).work_index, 107);
  equal(workIdentity({ ...p, long_fraction: 0 }, 7).work_class, 'short');
  equal(workIdentity({ ...p, long_fraction: 1 }, 7).work_class, 'long');
  equal([0, 42, 80, 85, 87, 100, 109, 172, 187, 190].map(i => workIdentity(p, i).work_class),
    ['short', 'long', 'long', 'long', 'long', 'short', 'long', 'long', 'long', 'long']);
  equal(workIdentity({ ...p, workload_seed: '18446744073709551615' }, 0).work_class, 'long');
  equal(workIdentity({ ...p, workload_seed: '0' }, 40).work_class, 'long');
  equal(workIdentity({ ...p, workload_seed: '18446744073709551615' }, 9007199254740991).work_class, 'short');
  rejects(() => workIdentity(p, Number.MAX_SAFE_INTEGER + 1));
  equal(plannedIterations(p), 10);
  const burst = { ...p, stages: [{ duration_ms: 1000, target_rate_rps: 10 },
    { duration_ms: 0, target_rate_rps: 30 }, { duration_ms: 1000, target_rate_rps: 30 }] };
  equal(plannedIterations(burst), 40);
  equal(plannedIterations({ ...p, stages: [{ duration_ms: 1000, target_rate_rps: 20 }] }), 15);
  equal(buildOptions(burst).scenarios.work.stages[1], { duration: '0ms', target: 30 });
  equal(buildOptions(p).maxRedirects, 0);
  const guarded = buildOptions(p).scenarios.work;
  equal(guarded.stages.slice(-2), [{ duration: '0ms', target: 0 }, { duration: '1000ms', target: 0 }]);
  equal(guarded.gracefulStop, '4000ms');
  equal(guarded.stages.slice(0, p.stages.length), [{ duration: '1000ms', target: 10 }]);
  equal(plannedIterations({ ...p, stages: guarded.stages.map(s => ({ duration_ms: parseInt(s.duration, 10), target_rate_rps: s.target })) }), plannedIterations(p));
  for (const slack of [0, 50, 1000, 2500]) {
    const bounded = { ...p, graceful_stop_ms: p.client_deadline_ms + slack };
    const before = JSON.stringify(bounded), runtime = buildOptions(bounded).scenarios.work;
    const tail = Math.min(1000, slack);
    equal(runtime.stages.length, p.stages.length + (tail ? 2 : 0));
    equal(runtime.stages.reduce((n, s) => n + parseInt(s.duration, 10), 0) + parseInt(runtime.gracefulStop, 10), 1000 + bounded.graceful_stop_ms);
    equal(parseInt(runtime.gracefulStop, 10) >= bounded.client_deadline_ms, true);
    equal(JSON.stringify(bounded), before);
  }
  const frozen = Object.freeze({ ...p, stages: Object.freeze(p.stages.map(s => Object.freeze({ ...s }))) });
  equal(buildOptions(frozen).scenarios.work.stages.length, 3);
  const emissionTimes = Array.from({ length: 10 }, (_, i) => 50 + (i + 1) * 100);
  equal(emissionTimes.filter(t => t < 1000).length, 9);
  equal(emissionTimes.filter(t => t < 2000).length, 10);
  equal(nativeTiming({ duration: .1234567 }).native_http_duration_ns, 123457);
  equal(nativeTiming({ duration: 0 }).native_http_duration_ns, 0);
  equal(nativeTiming({ duration: -1 }).timing_null_reason, 'invalid_native_duration');
  equal(nativeTiming(null).native_http_duration_ms, null);
  equal(nativeTiming({ duration: NaN }).native_http_duration_ns, null);
  equal(nativeTiming({ duration: Infinity }).native_http_duration_ns, null);
  const identity = workIdentity(p, 0);
  const res = { status: 200, error_code: 0, timings: { duration: .1234567, blocked: 0, connecting: 0, tls_handshaking: 0 },
    body: JSON.stringify({ schema_version: 1, run_id: p.run_id, request_id: identity.request_id, replica_id: 'a', result: 'xx' }) };
  const e = clientEvent(p, identity, res, 1000, 1002, 900);
  equal(e.outcome, 'success');
  equal(e.full_call_duration_ns, 2000000);
  equal(e.duration_ns, e.terminal_offset_ns - e.send_offset_ns);
  equal(e.native_http_duration_ms, .1234567);
  equal(clientEvent(p, identity, { ...res, timings: null }, 1000, 1002, 900).outcome, 'success');
  equal(clientEvent(p, identity, { ...res, body: '{}' }, 1000, 1002, 900).outcome, 'invalid_response');
  equal(clientEvent(p, identity, { status: 0, error_code: 1050 }, 1000, 1002, 900).outcome, 'deadline');
  equal(clientEvent(p, identity, { status: 0, error_code: 1212 }, 1000, 1002, 900).outcome, 'transport_error');
  equal(clientEvent(p, identity, { status: 302, body: '' }, 1000, 1002, 900).outcome, 'invalid_response');
  const queue = { status: 503, body: JSON.stringify({ schema_version: 1, error_code: 'queue_full', request_id: identity.request_id, replica_id: 'a' }) };
  equal(clientEvent(p, identity, queue, 1000, 1002, 900).outcome, 'queue_full');
  // Literal HTTP v1 contract, independent of the implementation's lookup.
  for (const [code, status, expected] of [
    ['invalid_request', 400, 'invalid_request'], ['request_too_large', 413, 'request_too_large'],
    ['queue_full', 503, 'queue_full'], ['router_overload', 503, 'router_overload'],
    ['no_healthy', 503, 'no_healthy'], ['unavailable', 503, 'upstream_failure'],
    ['upstream_5xx', 500, 'upstream_failure'], ['deadline', 504, 'deadline'],
    ['transport_error', 502, 'transport_error'], ['invalid_response', 502, 'invalid_response'],
    ['client_cancel', 502, 'client_cancel'], ['not_sent', 502, 'not_sent'],
    ['internal_error', 502, 'upstream_failure']]) {
    const body = JSON.stringify({ schema_version: 1, error_code: code, request_id: identity.request_id, replica_id: 'a' });
    equal(clientEvent(p, identity, { status, body }, 1000, 1002, 900).outcome, expected);
    for (const wrongStatus of [200, 400, 418, 500, 502, 503, 504]) {
      if (wrongStatus === status) continue;
      const invalid = clientEvent(p, identity, { status: wrongStatus, body }, 1000, 1002, 900);
      equal([invalid.outcome, invalid.error_code, invalid.replica_id, invalid.status],
        ['invalid_response', 'invalid_response', null, wrongStatus]);
    }
  }
  equal(clientEvent(p, identity, { ...queue, body: queue.body.replace('queue_full', 'upstream_failure') }, 1000, 1002, 900).outcome, 'invalid_response');
  rejects(() => clientEvent(p, identity, res, 1000, 999, 900));
  rejects(() => clientEvent(p, identity, res, 1000, 1002, 1001));
  const summary = summarize(p, { metrics: { arr_started: { values: { count: 9 } }, arr_terminal: { values: { count: 9 } },
    iterations: { values: { count: 9 } }, dropped_iterations: { values: { count: 1 } } } });
  equal([summary.planned, summary.actual, summary.terminal, summary.dropped_iterations], [10, 9, 9, 1]);
  rejects(() => summarize(p, { metrics: {} }));
  const meta = { kind: 'arrclock_feasibility_custom', epoch_id: 'a'.repeat(32), go_version: 'go1.27.2',
    epoch_has_monotonic: true, scenario_has_monotonic: true, scenario_present: true,
    accuracy_verified: false, research_results: false };
  equal(monotonicIdentity(meta).clock_source, CLOCK_SOURCE);
  const marker = monotonicAnchor(p, 'work', 0, 100, 200, meta);
  equal([marker.scenario_start_ns, marker.observed_ns, marker.epoch_id], [100, 200, meta.epoch_id]);
  equal(Object.prototype.hasOwnProperty.call(marker, 'scenario_start_unix_ms'), false);
  for (const changed of [{ epoch_id: 'bad' }, { go_version: 'go1.26.8' }, { epoch_has_monotonic: false },
    { accuracy_verified: true }, { research_results: true }, { kind: 'other' }]) rejects(() => monotonicIdentity({ ...meta, ...changed }));
  for (const [origin, observed] of [[200, 100], [-1, 100], [0, Number.MAX_SAFE_INTEGER + 1]]) rejects(() => monotonicAnchor(p, 'work', 0, origin, observed, meta));
  rejects(() => monotonicAnchor(p, 'work', 0, 100, 200, { ...meta, scenario_has_monotonic: false }));
  rejects(() => monotonicAnchor(p, 'other', 0, 100, 200, meta));
  rejects(() => monotonicAnchor(p, 'work', 1, 100, 200, meta));
  const fine = monotonicClientEvent(p, identity, res, 1000000, 1001234, 999000);
  equal([fine.send_offset_ns, fine.terminal_offset_ns, fine.duration_ns, fine.full_call_duration_ns], [1000, 2234, 1234, 1234]);
  for (const response of [res, queue, { status: 418, body: queue.body }, { status: 0, error_code: 1050 }]) {
    equal(monotonicClientEvent(p, identity, response, 1000000000, 1002000000, 900000000),
      clientEvent(p, identity, response, 1000, 1002, 900));
  }
  for (const values of [[100, 99, 0], [0, 100, 1], [0, Number.MAX_SAFE_INTEGER + 1, 0], [false, 100, 0]]) rejects(() => monotonicClientEvent(p, identity, res, ...values));
  equal(monotonicClientEvent(p, identity, res, 100, 100, 0).duration_ns, 0);
  const failure = monotonicFailure(identity, 201, 200, 100, 'backwards');
  equal([failure.before_source_ns, failure.after_source_ns, failure.scenario_start_source_ns], [201, 200, 100]);
  equal(Object.prototype.hasOwnProperty.call(failure, 'before_unix_ms'), false);
  const monoCounts = monotonicSummary(p, { metrics: { arr_started: { values: { count: 9 } }, arr_terminal: { values: { count: 9 } },
    iterations: { values: { count: 9 } }, dropped_iterations: { values: { count: 1 } } } }, meta);
  equal([monoCounts.planned, monoCounts.actual, monoCounts.terminal, monoCounts.dropped_iterations], [10, 9, 9, 1]);
  equal(monoCounts.kind, 'monotonic_generator_summary');
  equal(Object.prototype.hasOwnProperty.call(monoCounts, 'k6_version'), false);
  equal(validateMonotonicClockEndpoint('http://127.0.0.1:1234/clock/v1/monotonic-probe'), 'http://127.0.0.1:1234/clock/v1/monotonic-probe');
  for (const url of ['https://host/clock/v1/monotonic-probe', 'http://u@host/clock/v1/monotonic-probe', 'http://host/clock/v1/probe', 'http://host/clock/v1/monotonic-probe?q=1']) rejects(() => validateMonotonicClockEndpoint(url));
  const monoProbes = [];
  for (let i = 0; i < 3; i++) {
    const request = monotonicProbeRequest(p.run_id, i, 10 + i * 10, meta);
    const reply = { status: 200, body: JSON.stringify({ ...request, acknowledged: true }) };
    monoProbes.push(monotonicProbeAck(request, reply, 15 + i * 10));
    for (const change of [{ epoch_id: 'b'.repeat(32) }, { sent_source_ns: 0 }, { acknowledged: false }, { extra: 0 }]) rejects(() => monotonicProbeAck(request, { ...reply, body: JSON.stringify({ ...request, acknowledged: true, ...change }) }, 15 + i * 10));
    rejects(() => monotonicProbeAck(request, { ...reply, status: 503 }, 15 + i * 10));
    rejects(() => monotonicProbeAck(request, reply, 9 + i * 10));
  }
  const bound = boundMonotonicAnchor(p, 'work', 0, 100, 101, meta, monoProbes);
  equal([bound.kind, bound.clock_probes.length, bound.clock_probes[2].received_source_ns], ['producer_monotonic_bound_anchor', 3, 35]);
  for (const probes of [[], monoProbes.slice(1), [...monoProbes].reverse(), [monoProbes[0], { ...monoProbes[1], received_source_ns: 101 }, monoProbes[2]]]) rejects(() => boundMonotonicAnchor(p, 'work', 0, 100, 101, meta, probes));
  for (const value of [-1, 3, null]) rejects(() => monotonicProbeRequest(p.run_id, value, 10, meta));
  rejects(() => monotonicProbeRequest(p.run_id, 0, Number.MAX_SAFE_INTEGER + 1, meta));
  return checks;
}

export default function () { console.log(`ARR_SELFTEST ${runSelfTests()} passed`); }
