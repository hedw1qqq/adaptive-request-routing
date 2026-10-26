import exec from 'k6/execution';
import { parseStrictJSON } from './core.mjs';
import { plan } from './workload.mjs';
import { runMonotonicWorkload } from './monotonic-workload.mjs';
import { validateEqualTargets, equalTarget } from './equal-direct-core.mjs';
export { options, setup, handleSummary } from './monotonic-workload.mjs';

if (__ENV.ARR_EQUAL_DIRECT !== '1' || !__ENV.ARR_EQUAL_TARGETS) throw new Error('equal direct opt-in/mapping required');
const targets = validateEqualTargets(parseStrictJSON(open(__ENV.ARR_EQUAL_TARGETS)));
export default function (data) {
  const target = equalTarget(targets, plan.index_offset + exec.scenario.iterationInTest);
  return runMonotonicWorkload(data, target.endpoint);
}
