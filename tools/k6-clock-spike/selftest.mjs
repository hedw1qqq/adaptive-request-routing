import * as clock from 'k6/x/arrclock_spike';
import exec from 'k6/execution';

export const options = {
  scenarios: { probe: { executor: 'per-vu-iterations', vus: 4, iterations: 1, maxDuration: '2s' } },
};

function check(ok, reason) { if (!ok) throw new Error(reason); }

export function setup() {
  const meta = clock.metadata();
  check(meta.kind === 'arrclock_feasibility_custom' && meta.epoch_has_monotonic, 'root source');
  check(meta.scenario_present === false, 'setup must not have scenario');
  let rejected = false;
  try { clock.scenarioOriginNS(); } catch (_) { rejected = true; }
  check(rejected, 'setup scenario access must reject, not produce zero');
  const now = clock.nowNS();
  check(Number.isSafeInteger(now) && now >= 0, 'setup safe ns');
  console.log(`CLOCK_SPIKE_SETUP ${JSON.stringify({ ...meta, scenario_access_rejected: rejected, now_ns: now })}`);
  return { epoch_id: meta.epoch_id, setup_ns: now };
}

export default function (data) {
  const meta = clock.metadata(), origin = clock.scenarioOriginNS();
  check(meta.epoch_id === data.epoch_id, 'epoch must be common with setup and VUs');
  check(meta.scenario_has_monotonic && Number.isSafeInteger(origin) && origin >= data.setup_ns, 'actual scenario source');
  let previous = clock.nowNS(), smallest = Number.MAX_SAFE_INTEGER;
  check(previous >= origin, 'now before scenario origin');
  const realWall = Date.now;
  let fakeWall = 2000000000000;
  try {
    // Isolated JS fixture only. Do not alter the OS clock or k6 native timing.
    Date.now = () => --fakeWall;
    for (let i = 0; i < 1000; i++) {
      const wallBefore = Date.now(), current = clock.nowNS(), wallAfter = Date.now();
      check(wallAfter < wallBefore, 'backwards wall fixture');
      check(Number.isSafeInteger(current) && current >= previous, 'monotonic ns must not follow Date.now');
      smallest = Math.min(smallest, current - previous); previous = current;
    }
  } finally { Date.now = realWall; }
  console.log(`CLOCK_SPIKE_VU ${JSON.stringify({ ...meta, vu: exec.vu.idInTest,
    scenario_origin_ns: origin, terminal_ns: previous, readings: 1000,
    minimum_delta_ns: smallest, backwards_js_wall_fixture: true })}`);
}
