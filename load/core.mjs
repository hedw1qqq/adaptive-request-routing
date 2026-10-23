// Pure generator logic: no k6 imports, IO, clocks or policy inputs.
const MAX = Number.MAX_SAFE_INTEGER;
const MASK64 = (1n << 64n) - 1n;
function requireValue(ok, message) { if (!ok) throw new Error(message); }
function integer(value, min = 0, max = MAX) { return Number.isSafeInteger(value) && value >= min && value <= max; }
function identifier(value, max) { return typeof value === 'string' && value.trim() !== '' && Array.from(value).length <= max; }
function keys(value, expected) {
  requireValue(value !== null && typeof value === 'object' && !Array.isArray(value), 'object required');
  requireValue(Object.keys(value).length === expected.length && expected.every(k => Object.prototype.hasOwnProperty.call(value, k)), 'unknown/missing keys');
}

// JSON.parse alone silently accepts duplicate keys. Scan the same token grammar
// first, including nested objects and escaped spellings of the same key.
export function parseStrictJSON(text) {
  requireValue(typeof text === 'string', 'JSON text required');
  const tokens = /\s*("(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"|true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|[{}\[\]:,])/gy;
  const list = [];
  while (tokens.lastIndex < text.length) {
    const pos = tokens.lastIndex;
    const m = tokens.exec(text);
    if (!m) { requireValue(text.slice(pos).trim() === '', 'invalid JSON token'); break; }
    list.push(m[1]);
  }
  let at = 0;
  function take(expected) { requireValue(list[at++] === expected, 'invalid JSON structure'); }
  function value() {
    const token = list[at++];
    requireValue(token !== undefined, 'missing JSON value');
    if (token === '{') {
      const seen = new Set();
      if (list[at] === '}') { at++; return; }
      do {
        const key = list[at++];
        requireValue(key && key[0] === '"', 'invalid JSON key');
        const decoded = JSON.parse(key);
        requireValue(!seen.has(decoded), 'duplicate JSON key'); seen.add(decoded);
        take(':'); value();
        if (list[at] !== ',') break;
        at++;
      } while (true);
      take('}');
    } else if (token === '[') {
      if (list[at] === ']') { at++; return; }
      do { value(); if (list[at] !== ',') break; at++; } while (true);
      take(']');
    } else {
      requireValue(token[0] === '"' || /^(true|false|null|-?\d)/.test(token), 'invalid JSON value');
    }
  }
  value(); requireValue(at === list.length, 'trailing JSON data');
  return JSON.parse(text);
}

export function validatePlan(p) {
  keys(p, ['schema_version', 'protocol_version', 'run_id', 'endpoint', 'workload_seed', 'profile', 'response_bytes', 'long_fraction', 'index_offset', 'start_rate_rps', 'stages', 'preallocated_vus', 'max_vus', 'client_deadline_ms', 'graceful_stop_ms']);
  requireValue(p.schema_version === 1 && p.protocol_version === 2, 'unsupported protocol');
  requireValue(identifier(p.run_id, 64), 'invalid run ID');
  requireValue(typeof p.endpoint === 'string' && /^http:\/\/[a-zA-Z0-9.\-\[\]:]+\/v1\/work$/.test(p.endpoint), 'invalid endpoint');
  requireValue(typeof p.workload_seed === 'string' && /^(0|[1-9]\d{0,19})$/.test(p.workload_seed) && BigInt(p.workload_seed) <= MASK64, 'invalid uint64 seed');
  requireValue(['delay', 'cpu'].includes(p.profile) && integer(p.response_bytes, 1, 4096), 'invalid workload');
  requireValue(Number.isFinite(p.long_fraction) && p.long_fraction >= 0 && p.long_fraction <= 1, 'invalid long fraction');
  requireValue(integer(p.index_offset) && integer(p.start_rate_rps, 0, 1000000000), 'invalid index/rate');
  requireValue(integer(p.preallocated_vus, 1, 1000000) && p.max_vus === p.preallocated_vus, 'VU allocation must be fixed');
  requireValue(integer(p.client_deadline_ms, 1, 600000) && integer(p.graceful_stop_ms, p.client_deadline_ms, 600000), 'invalid deadline/drain');
  requireValue(Array.isArray(p.stages) && p.stages.length > 0 && p.stages.length <= 4096, 'invalid stages');
  let duration = 0;
  for (const s of p.stages) {
    keys(s, ['duration_ms', 'target_rate_rps']);
    requireValue(integer(s.duration_ms) && integer(s.target_rate_rps, 0, 1000000000), 'invalid stage');
    duration += s.duration_ms;
  }
  requireValue(duration > 0 && integer((duration + p.graceful_stop_ms) * 1000000), 'unsafe duration offsets');
  requireValue(plannedIterations(p) >= 1 && integer(p.index_offset + plannedIterations(p) + 1), 'unsafe work index extent or empty plan');
  return p;
}

export function plannedIterations(p) {
  let rate = p.start_rate_rps;
  let area = 0;
  for (const s of p.stages) {
    area += (rate + s.target_rate_rps) * .5 * s.duration_ms / 1000;
    rate = s.target_rate_rps;
  }
  requireValue(Number.isFinite(area) && area >= 0 && area <= MAX, 'unsafe planned count');
  return Math.floor(area); // pinned executor schedules arrivals at integral area crossings
}

export function validateClockEndpoint(url) {
  requireValue(typeof url === 'string' && url.length <= 2048 && /^http:\/\/[a-zA-Z0-9.\-\[\]:]+\/clock\/v1\/probe$/.test(url), 'invalid private clock endpoint');
  return url;
}

export function clockProbeHeaders(token) {
  const headers = { 'Content-Type': 'application/json' };
  if (token === undefined) return headers;
  requireValue(typeof token === 'string' && /^[0-9a-fA-F]{64}$/.test(token), 'invalid private clock credential');
  headers.Authorization = `Bearer ${token}`;
  return headers;
}

export function clockProbeAck(request, response, receivedMS) {
  requireValue(response && response.status === 200 && integer(receivedMS) && receivedMS >= request.sent_unix_ms && integer((receivedMS - request.sent_unix_ms) * 1000000), 'failed/backward clock probe');
  const ack = parseStrictJSON(response.body);
  keys(ack, ['schema_version', 'protocol_version', 'run_id', 'probe_id', 'sent_unix_ms', 'acknowledged']);
  requireValue(ack.acknowledged === true && Object.keys(request).every(k => ack[k] === request[k]), 'mismatched clock probe ACK');
  return { probe_id: request.probe_id, sent_unix_ms: request.sent_unix_ms, received_unix_ms: receivedMS };
}

export function producerAnchor(p, scenario, iteration, originMS, observedMS, probes) {
  requireValue(scenario === 'work' && iteration === 0 && integer(originMS) && integer(observedMS) && observedMS >= originMS && integer((observedMS - originMS) * 1000000), 'invalid producer origin');
  requireValue(Array.isArray(probes) && (probes.length === 0 || probes.length === 3), 'incomplete clock probes');
  let previous = 0;
  for (let i = 0; i < probes.length; i++) {
    const q = probes[i];
    keys(q, ['probe_id', 'sent_unix_ms', 'received_unix_ms']);
    requireValue(q.probe_id === `p${i}` && integer(q.sent_unix_ms) && integer(q.received_unix_ms) && q.sent_unix_ms >= previous && q.received_unix_ms >= q.sent_unix_ms && q.received_unix_ms <= originMS && integer((observedMS - q.sent_unix_ms) * 1000000), 'invalid clock probe order');
    previous = q.received_unix_ms;
  }
  return { schema_version: 1, protocol_version: 2, kind: 'producer_anchor', run_id: p.run_id,
    scenario, iteration_index: iteration, scenario_start_unix_ms: originMS, observed_unix_ms: observedMS, clock_probes: probes };
}

export function buildOptions(p) {
  validatePlan(p);
  // ADR0050: k6 activates VUs after creating its regular-duration deadline.
  // Reserve a zero-arrival tail for visiting late logical slots, inside drain.
  const guardMS = Math.min(1000, p.graceful_stop_ms - p.client_deadline_ms);
  const stages = p.stages.map(s => ({ duration: `${s.duration_ms}ms`, target: s.target_rate_rps }));
  if (guardMS > 0) stages.push({ duration: '0ms', target: 0 }, { duration: `${guardMS}ms`, target: 0 });
  return { discardResponseBodies: false, maxRedirects: 0, throw: false, noConnectionReuse: false,
    noVUConnectionReuse: false, systemTags: ['status', 'method', 'name', 'scenario', 'expected_response'],
    scenarios: { work: { executor: 'ramping-arrival-rate', startRate: p.start_rate_rps, timeUnit: '1s',
      preAllocatedVUs: p.preallocated_vus, maxVUs: p.max_vus, gracefulStop: `${p.graceful_stop_ms - guardMS}ms`,
      stages } } };
}

export function mix64(x) {
  x = (x + 0x9e3779b97f4a7c15n) & MASK64;
  x = ((x ^ (x >> 30n)) * 0xbf58476d1ce4e5b9n) & MASK64;
  x = ((x ^ (x >> 27n)) * 0x94d049bb133111ebn) & MASK64;
  return x ^ (x >> 31n);
}

export function workIdentity(p, iteration) {
  const index = p.index_offset + iteration;
  requireValue(integer(iteration) && integer(index), 'unsafe iteration index');
  const uniform = Number(mix64((BigInt(p.workload_seed) + mix64(BigInt(index))) & MASK64) >> 11n) / 9007199254740992;
  return { schema_version: 1, run_id: p.run_id, request_id: `${p.run_id}:${index}`, work_index: index,
    work_class: uniform < p.long_fraction ? 'long' : 'short' };
}

export function nativeTiming(timings) {
  const ms = timings && timings.duration;
  let reason = null;
  if (ms === undefined || ms === null) reason = 'missing_native_duration';
  else if (typeof ms !== 'number' || !Number.isFinite(ms) || ms < 0 || !integer(Math.round(ms * 1000000))) reason = 'invalid_native_duration';
  return { native_http_duration_ms: reason ? null : ms,
    native_http_duration_ns: reason ? null : Math.round(ms * 1000000), timing_null_reason: reason };
}

function optionalTiming(value) { return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null; }
// HTTP v1 /v1/work responses, not the broader public Outcome/admin enums.
const errorStatus = Object.freeze({ invalid_request: 400, request_too_large: 413,
  queue_full: 503, router_overload: 503, no_healthy: 503, unavailable: 503,
  upstream_5xx: 500, deadline: 504, transport_error: 502, client_cancel: 502,
  invalid_response: 502, not_sent: 502, internal_error: 502 });
const upstreamErrors = new Set(['upstream_5xx', 'unavailable', 'internal_error']);

// Failure-only diagnostic: preserve the observed clocks, including backwards
// values. This is never a client terminal and never repairs an invalid run.
export function clientObservationFailure(request, beforeMS, afterMS, originMS, error) {
  return { kind: 'client_observation_failure', run_id: request.run_id,
    request_id: request.request_id, work_index: request.work_index,
    before_unix_ms: beforeMS, after_unix_ms: afterMS, scenario_start_unix_ms: originMS,
    reason: String(error) };
}

export function clientEvent(p, request, response, beforeMS, afterMS, originMS) {
  requireValue(integer(beforeMS) && integer(afterMS) && integer(originMS) && afterMS >= beforeMS && beforeMS >= originMS, 'invalid/backward client clock');
  const send = (beforeMS - originMS) * 1000000;
  const end = (afterMS - originMS) * 1000000;
  requireValue(integer(send) && integer(end), 'unsafe client offsets');
  return eventFromOffsets(p, request, response, send, end);
}

export function monotonicClientEvent(p, request, response, beforeNS, afterNS, originNS) {
  requireValue(integer(beforeNS) && integer(afterNS) && integer(originNS) && afterNS >= beforeNS && beforeNS >= originNS, 'invalid/backward monotonic client clock');
  return eventFromOffsets(p, request, response, beforeNS - originNS, afterNS - originNS);
}

function eventFromOffsets(p, request, response, send, end) {
  const r = response || {};
  const status = integer(r.status, 100, 599) ? r.status : null;
  let outcome = 'invalid_response', error = 'invalid_response', replica = null;
  let body = null;
  if (status !== null) { try { body = parseStrictJSON(r.body); } catch (_) { /* retained invalid_response */ } }
  if (status === 200) {
    try {
      keys(body, ['schema_version', 'run_id', 'request_id', 'replica_id', 'result']);
      requireValue(body.schema_version === 1 && body.run_id === request.run_id && body.request_id === request.request_id && identifier(body.replica_id, 64), 'invalid success envelope');
      requireValue(p.profile === 'delay' ? body.result === 'x'.repeat(p.response_bytes) : typeof body.result === 'string' && /^[0-9a-f]{16}$/.test(body.result), 'invalid result');
      outcome = 'success'; error = null; replica = body.replica_id;
    } catch (_) { /* retain invalid_response */ }
  } else if (status === null) {
    outcome = r.error_code === 1050 ? 'deadline' : 'transport_error';
    error = integer(r.error_code, 1) ? `k6:${r.error_code}` : outcome;
  } else if (status >= 400 && body !== null) {
    try {
      keys(body, ['schema_version', 'error_code', 'request_id', 'replica_id']);
      requireValue(body.schema_version === 1 && identifier(body.error_code, 128) && (body.request_id === null || body.request_id === request.request_id) && (body.replica_id === null || identifier(body.replica_id, 64)), 'invalid error envelope');
      requireValue(Object.prototype.hasOwnProperty.call(errorStatus, body.error_code) && errorStatus[body.error_code] === status, 'inconsistent HTTP status/error_code');
      error = body.error_code; replica = body.replica_id;
      outcome = upstreamErrors.has(error) ? 'upstream_failure' : error;
    } catch (_) { /* retain invalid_response */ }
  }
  return { schema_version: 1, protocol_version: 2, run_id: p.run_id, request_id: request.request_id,
    work_index: request.work_index, work_class: request.work_class, send_offset_ns: send, terminal_offset_ns: end,
    duration_ns: end - send, full_call_duration_ns: end - send, ...nativeTiming(r.timings),
    timings: { blocked: optionalTiming(r.timings && r.timings.blocked), connecting: optionalTiming(r.timings && r.timings.connecting), tls_handshaking: optionalTiming(r.timings && r.timings.tls_handshaking) },
    status, outcome, error_code: error, replica_id: replica };
}

export function summarize(p, data) {
  function count(name, optional = false) {
    const metric = data.metrics && data.metrics[name];
    if (!metric && optional) return 0;
    const n = metric && metric.values && metric.values.count;
    requireValue(integer(n), `missing/invalid legacy summary counter ${name}`);
    return n;
  }
  const actual = count('arr_started'), terminal = count('arr_terminal');
  return { schema_version: 1, protocol_version: 2, run_id: p.run_id, planned: plannedIterations(p), actual, terminal,
    dropped_iterations: count('dropped_iterations', true), iterations: count('iterations'),
    preallocated_vus: p.preallocated_vus, max_vus: p.max_vus,
    achieved_rate_rps: actual * 1000 / p.stages.reduce((sum, s) => sum + s.duration_ms, 0), k6_version: '2.3.0' };
}
