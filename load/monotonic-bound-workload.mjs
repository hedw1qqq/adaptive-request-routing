import * as mono from 'k6/x/arrclock_spike';
import http from 'k6/http';
import exec from 'k6/execution';
import { plan, options, runWorkload } from './workload.mjs';
import { monotonicClientEvent, clockProbeHeaders } from './core.mjs';
import { monotonicIdentity, monotonicSummary, monotonicFailure } from './monotonic-core.mjs';
import { monotonicProbeRequest, monotonicProbeAck, boundMonotonicAnchor, validateMonotonicClockEndpoint } from './monotonic-bound-core.mjs';

export { options };
if (__ENV.ARR_MONOTONIC_BOUND !== '1' || __ENV.ARR_MONOTONIC_DIRECT !== undefined) throw new Error('bound monotonic producer requires exclusive opt-in');
const endpoint = validateMonotonicClockEndpoint(__ENV.ARR_CLOCK_ENDPOINT);
const headers = clockProbeHeaders(__ENV.ARR_CLOCK_TOKEN);
monotonicIdentity(mono.metadata());
export function setup() {
  const identity = monotonicIdentity(mono.metadata()), probes = [];
  for (let i = 0; i < 3; i++) {
    const request = monotonicProbeRequest(plan.run_id, i, mono.nowNS(), mono.metadata());
    const response = http.post(endpoint, JSON.stringify(request), { headers, timeout: '1000ms', redirects: 0,
      responseType: 'text', tags: { name: 'control monotonic clock probe' } });
    const received = mono.nowNS();
    probes.push(monotonicProbeAck(request, response, received));
  }
  return { identity, clock_probes: probes };
}
let origin, checkedEpoch = false;
const clock = {
  now: () => mono.nowNS(), origin: () => { if (origin === undefined) origin = mono.scenarioOriginNS(); return origin; },
  anchorPrefix: 'ARR_MONO_BOUND_ANCHOR',
  anchor: (data, start) => boundMonotonicAnchor(plan, exec.scenario.name, exec.scenario.iterationInTest,
    start, mono.nowNS(), mono.metadata(), data.clock_probes),
  event: monotonicClientEvent, failure: monotonicFailure,
};
export default function (data) {
  if (!checkedEpoch) {
    if (monotonicIdentity(mono.metadata()).epoch_id !== data.identity.epoch_id) throw new Error('different setup/VU epochs');
    checkedEpoch = true;
  }
  return runWorkload(data, clock);
}
export function handleSummary(data) {
  return { stdout: `ARR_MONO_SUMMARY ${JSON.stringify(monotonicSummary(plan, data, mono.metadata()))}\n` };
}
