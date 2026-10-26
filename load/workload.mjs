import http from 'k6/http';
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';
import { parseStrictJSON, validatePlan, buildOptions, workIdentity, clientEvent, clientObservationFailure, summarize,
  validateClockEndpoint, clockProbeAck, producerAnchor, clockProbeHeaders } from './core.mjs';

if (!__ENV.ARR_LOAD_PLAN) throw new Error('ARR_LOAD_PLAN path is required');
export const plan = validatePlan(parseStrictJSON(open(__ENV.ARR_LOAD_PLAN)));
export const options = buildOptions(plan);
const started = new Counter('arr_started');
const terminal = new Counter('arr_terminal');
export function setup() {
  const clockEndpoint = __ENV.ARR_CLOCK_ENDPOINT ? validateClockEndpoint(__ENV.ARR_CLOCK_ENDPOINT) : null;
  const clockHeaders = clockProbeHeaders(__ENV.ARR_CLOCK_TOKEN);
  if (__ENV.ARR_CLOCK_TOKEN !== undefined && !clockEndpoint) throw new Error('private clock credential requires endpoint');
  const probes = [];
  if (clockEndpoint) {
    for (let i = 0; i < 3; i++) {
      const request = { schema_version: 1, protocol_version: 2, run_id: plan.run_id, probe_id: `p${i}`, sent_unix_ms: Date.now() };
      const response = http.post(clockEndpoint, JSON.stringify(request), {
        headers: clockHeaders, timeout: '1000ms', redirects: 0,
        responseType: 'text', tags: { name: 'control clock probe' } });
      probes.push(clockProbeAck(request, response, Date.now()));
    }
  }
  return { clock_probes: probes };
}

const wallClock = {
  now: () => Date.now(), origin: () => exec.scenario.startTime,
  anchor: (data, origin) => producerAnchor(plan, exec.scenario.name,
    exec.scenario.iterationInTest, origin, Date.now(), data.clock_probes),
  anchorPrefix: 'ARR_ANCHOR', event: clientEvent, failure: clientObservationFailure,
};

export function runWorkload(data, clock, endpoint = plan.endpoint) {
  const origin = clock.origin();
  if (exec.scenario.iterationInTest === 0) {
    // Source origin, not stdout receipt/container launch. No per-request probe.
    console.log(`${clock.anchorPrefix} ${JSON.stringify(clock.anchor(data, origin))}`);
  }
  const request = workIdentity(plan, exec.scenario.iterationInTest);
  const body = JSON.stringify(request);
  const params = { headers: { 'Content-Type': 'application/json' }, timeout: `${plan.client_deadline_ms}ms`,
    redirects: 0, responseType: 'text', tags: { name: 'POST /v1/work' } };
  started.add(1);
  const before = clock.now();
  let response;
  let thrown = null;
  try { response = http.post(endpoint, body, params); } catch (error) { thrown = error; }
  const after = clock.now();
  try {
    // Unexpected script/HTTP exceptions invalidate the run; never pretend they
    // prove a transport attempt or silently discard an interrupted iteration.
    if (thrown) throw thrown;
    const event = clock.event(plan, request, response, before, after, origin);
    console.log(`ARR_EVENT ${JSON.stringify(event)}`);
    terminal.add(1);
    if (event.error_code === 'internal_error') exec.test.fail('router internal accounting error');
  } catch (error) {
    console.error(`generator observation diagnostic ${JSON.stringify(clock.failure(
      request, before, after, origin, error))}`);
    exec.test.fail(`generator observation failure: ${String(error)}`);
  }
}

export default function (data) { return runWorkload(data, wallClock); }

export function handleSummary(data) {
  const summary = summarize(plan, data);
  return { stdout: `ARR_SUMMARY ${JSON.stringify(summary)}\n` };
}
