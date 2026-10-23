// Pure direct-producer clock DTOs. No k6 imports or clock reads.
import { summarize } from './core.mjs';

export const CLOCK_SOURCE = 'k6_go_monotonic_spike_v1';
export const CLOCK_MODULE = 'k6/x/arrclock_spike';
function check(ok, message) { if (!ok) throw new Error(message); }
function ns(n) { return Number.isSafeInteger(n) && n >= 0; }

export function monotonicIdentity(meta) {
  check(meta && meta.kind === 'arrclock_feasibility_custom' && meta.go_version === 'go1.27.2' &&
    meta.epoch_has_monotonic === true && meta.accuracy_verified === false && meta.research_results === false &&
    typeof meta.epoch_id === 'string' && /^[0-9a-f]{32}$/.test(meta.epoch_id), 'unsupported monotonic module');
  return { clock_source: CLOCK_SOURCE, clock_module: CLOCK_MODULE, go_version: meta.go_version, epoch_id: meta.epoch_id };
}

export function monotonicAnchor(p, scenario, iteration, origin, observed, meta) {
  const identity = monotonicIdentity(meta);
  check(scenario === 'work' && iteration === 0 && meta.scenario_present === true && meta.scenario_has_monotonic === true,
    'invalid monotonic scenario');
  check(ns(origin) && ns(observed) && observed >= origin, 'invalid monotonic origin');
  return { schema_version: 1, protocol_version: 2, kind: 'producer_monotonic_anchor', run_id: p.run_id,
    scenario, iteration_index: iteration, ...identity, scenario_start_ns: origin, observed_ns: observed };
}

export function monotonicSummary(p, data, meta) {
  const identity = monotonicIdentity(meta);
  const { k6_version: ignoredLegacyVersion, ...counts } = summarize(p, data);
  return { ...counts, kind: 'monotonic_generator_summary', ...identity };
}

export function monotonicFailure(request, before, after, origin, error) {
  return { kind: 'client_observation_failure', clock_source: CLOCK_SOURCE, run_id: request.run_id,
    request_id: request.request_id, work_index: request.work_index,
    before_source_ns: before, after_source_ns: after, scenario_start_source_ns: origin, reason: String(error) };
}
