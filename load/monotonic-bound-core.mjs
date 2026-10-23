// Pure source/ACK contracts, no k6 imports, IO or clock reads.
import { parseStrictJSON, validateClockEndpoint } from './core.mjs';
import { CLOCK_SOURCE, monotonicIdentity, monotonicAnchor } from './monotonic-core.mjs';

function check(ok, reason) { if (!ok) throw new Error(reason); }
function ns(value) { return Number.isSafeInteger(value) && value >= 0; }
function keys(value, expected) {
  check(value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length === expected.length && expected.every(k => Object.prototype.hasOwnProperty.call(value, k)), 'unexpected monotonic clock fields');
}
export function validateMonotonicClockEndpoint(url) {
  const suffix = '/clock/v1/monotonic-probe';
  check(typeof url === 'string' && url.length <= 2048 && url.endsWith(suffix), 'invalid monotonic endpoint');
  validateClockEndpoint(url.slice(0, -suffix.length) + '/clock/v1/probe');
  return url;
}
export function monotonicProbeRequest(run, index, sent, meta) {
  const identity = monotonicIdentity(meta);
  check(typeof run === 'string' && run.trim() && run.length <= 64 && Number.isInteger(index) && index >= 0 && index < 3 && ns(sent), 'invalid monotonic probe');
  return { schema_version: 1, protocol_version: 2, kind: 'producer_monotonic_probe', run_id: run,
    probe_id: `p${index}`, clock_source: CLOCK_SOURCE, epoch_id: identity.epoch_id, sent_source_ns: sent };
}
export function monotonicProbeAck(request, response, received) {
  check(response && response.status === 200 && ns(request.sent_source_ns) && ns(received) && received >= request.sent_source_ns, 'failed/backward monotonic probe');
  const ack = parseStrictJSON(response.body);
  keys(ack, [...Object.keys(request), 'acknowledged']);
  check(ack.acknowledged === true && Object.keys(request).every(k => ack[k] === request[k]), 'monotonic ACK source mismatch');
  return { probe_id: request.probe_id, sent_source_ns: request.sent_source_ns, received_source_ns: received };
}
export function boundMonotonicAnchor(p, scenario, iteration, origin, observed, meta, probes) {
  const source = monotonicAnchor(p, scenario, iteration, origin, observed, meta);
  check(Array.isArray(probes) && probes.length === 3, 'three monotonic probes required');
  let previous = 0;
  for (let i = 0; i < probes.length; i++) {
    const q = probes[i]; keys(q, ['probe_id', 'sent_source_ns', 'received_source_ns']);
    check(q.probe_id === `p${i}` && ns(q.sent_source_ns) && ns(q.received_source_ns) && previous <= q.sent_source_ns && q.sent_source_ns <= q.received_source_ns && q.received_source_ns <= origin, 'invalid monotonic probe order');
    previous = q.received_source_ns;
  }
  return { ...source, kind: 'producer_monotonic_bound_anchor', clock_probes: probes.map(q => ({ ...q })) };
}
