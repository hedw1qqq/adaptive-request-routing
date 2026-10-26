import * as mono from 'k6/x/arrclock_spike';
import exec from 'k6/execution';
import { plan, options, runWorkload } from './workload.mjs';
import { monotonicClientEvent } from './core.mjs';
import { monotonicIdentity, monotonicAnchor, monotonicSummary, monotonicFailure } from './monotonic-core.mjs';

export { options };
if (__ENV.ARR_MONOTONIC_DIRECT !== '1') throw new Error('monotonic producer is direct-calibration opt-in only');
if (__ENV.ARR_CLOCK_ENDPOINT !== undefined || __ENV.ARR_CLOCK_TOKEN !== undefined) throw new Error('monotonic host binding is not implemented');
monotonicIdentity(mono.metadata());
let origin, checkedEpoch = false;
const clock = {
  now: () => mono.nowNS(),
  origin: () => { if (origin === undefined) origin = mono.scenarioOriginNS(); return origin; },
  anchorPrefix: 'ARR_MONO_ANCHOR',
  anchor: (_, start) => monotonicAnchor(plan, exec.scenario.name, exec.scenario.iterationInTest,
    start, mono.nowNS(), mono.metadata()),
  event: monotonicClientEvent, failure: monotonicFailure,
};
export function setup() { return { identity: monotonicIdentity(mono.metadata()) }; }
export function runMonotonicWorkload(data, endpoint = plan.endpoint) {
  if (!checkedEpoch) {
    if (monotonicIdentity(mono.metadata()).epoch_id !== data.identity.epoch_id) throw new Error('different setup/VU epochs');
    checkedEpoch = true;
  }
  return runWorkload(data, clock, endpoint);
}
export default function (data) { return runMonotonicWorkload(data); }
export function handleSummary(data) {
  return { stdout: `ARR_MONO_SUMMARY ${JSON.stringify(monotonicSummary(plan, data, mono.metadata()))}\n` };
}
