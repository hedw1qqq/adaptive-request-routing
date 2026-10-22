import http from 'k6/http';
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';
import { parseStrictJSON, validatePlan, buildOptions, workIdentity, clientEvent, clientObservationFailure, summarize,
  validateClockEndpoint, clockProbeAck, producerAnchor, clockProbeHeaders } from './core.mjs';

if (!__ENV.ARR_LOAD_PLAN) throw new Error('ARR_LOAD_PLAN path is required');
const plan = validatePlan(parseStrictJSON(open(__ENV.ARR_LOAD_PLAN)));
export const options = buildOptions(plan);
const started = new Counter('arr_started');
const terminal = new Counter('arr_terminal');
const clockEndpoint = __ENV.ARR_CLOCK_ENDPOINT ? validateClockEndpoint(__ENV.ARR_CLOCK_ENDPOINT) : null;
const clockHeaders = clockProbeHeaders(__ENV.ARR_CLOCK_TOKEN);
if (__ENV.ARR_CLOCK_TOKEN !== undefined && !clockEndpoint) throw new Error('private clock credential requires endpoint');

export function setup() {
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

export default function (data) {
  if (exec.scenario.iterationInTest === 0) {
    // Source origin, not stdout receipt/container launch. No per-request probe.
    console.log(`ARR_ANCHOR ${JSON.stringify(producerAnchor(plan, exec.scenario.name,
      exec.scenario.iterationInTest, exec.scenario.startTime, Date.now(), data.clock_probes))}`);
  }
  const request = workIdentity(plan, exec.scenario.iterationInTest);
  const body = JSON.stringify(request);
  const params = { headers: { 'Content-Type': 'application/json' }, timeout: `${plan.client_deadline_ms}ms`,
    redirects: 0, responseType: 'text', tags: { name: 'POST /v1/work' } };
  started.add(1);
  const before = Date.now();
  let response;
  let thrown = null;
  try { response = http.post(plan.endpoint, body, params); } catch (error) { thrown = error; }
  const after = Date.now();
  try {
    // Unexpected script/HTTP exceptions invalidate the run; never pretend they
    // prove a transport attempt or silently discard an interrupted iteration.
    if (thrown) throw thrown;
    const event = clientEvent(plan, request, response, before, after, exec.scenario.startTime);
    console.log(`ARR_EVENT ${JSON.stringify(event)}`);
    terminal.add(1);
    if (event.error_code === 'internal_error') exec.test.fail('router internal accounting error');
  } catch (error) {
    console.error(`generator observation diagnostic ${JSON.stringify(clientObservationFailure(
      request, before, after, exec.scenario.startTime, error))}`);
    exec.test.fail(`generator observation failure: ${String(error)}`);
  }
}

export function handleSummary(data) {
  const summary = summarize(plan, data);
  return { stdout: `ARR_SUMMARY ${JSON.stringify(summary)}\n` };
}
