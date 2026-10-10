import http from 'k6/http';
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';
import { parseStrictJSON, validatePlan, buildOptions, workIdentity, clientEvent, summarize } from './core.mjs';

if (!__ENV.ARR_LOAD_PLAN) throw new Error('ARR_LOAD_PLAN path is required');
const plan = validatePlan(parseStrictJSON(open(__ENV.ARR_LOAD_PLAN)));
export const options = buildOptions(plan);
const started = new Counter('arr_started');
const terminal = new Counter('arr_terminal');

export default function () {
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
    exec.test.fail(`generator observation failure: ${String(error)}`);
  }
}

export function handleSummary(data) {
  const summary = summarize(plan, data);
  return { stdout: `ARR_SUMMARY ${JSON.stringify(summary)}\n` };
}
