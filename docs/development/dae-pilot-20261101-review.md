# Exploratory DAE / Peak EWMA pilot: independent review (2026-11-02)

**Scope:** summary supplied separately by the project author for the 2026-11-01
pilot. Its local raw trees and reports are not committed to this repository and
were **not** available to this review. All below are descriptive observations,
not a primary analysis or authorization of scientific eligibility. The supplied
summary explicitly says H1/H2/H3 eligible=false, calibration/precision
unqualified, independent_backup=false.

## What the one-block report actually shows

N=4, c=4, Q=64, deterministic 10ms work, 1050 rps; 60s warmup and 140s
measurement. Replica-4 slows ×5 at measurement t=30s and recovers at t=100s.
Run order was no_age → DAE/default → Peak/default (one seed=1001).
The first 60s after degradation, successful full-call:

| Policy | p95 ms | p99 ms | SLO >100ms or error | HTTP errors |
|---|---:|---:|---:|---:|
| DAE/default | 30.664 | 51.701 | 6/62998 | 0 |
| Peak/default | 18.995 | 51.568 | 0/63000 | 0 |
| DAE/no_age | 19.108 | 51.265 | 0/63000 | 0 |

The six DAE violations are successful responses with long latency, not errors.
**All three policies had zero SLO violations in the first 5s of degradation**:
the primary H1 SLO signal is near the floor. Per-policy single-run p95 differs,
but this does not give a paired-block confidence interval or prove that pending
age caused the difference. DAE selected the degraded replica 2.65% in 40–90s
versus Peak's 3.67%, so *lower degraded selection share does not imply lower
overall p95*. Distribution across healthy replicas must be inspected.

## Code review findings and testable explanations

* routing/estimators.go intentionally implements
  (n+1)*max(fast_EWMA, slow_EWMA, beta*oldest_pending_age) for DAE, with no
  queue/available-workers term. For a healthy 4-worker replica with one 100ms-old
  request and 10ms EWMA, score=2×50=100ms. Another replica with two pending
  requests at 12ms EWMA has score=3×12=36ms. Thus age may steer a request
  away from a server with three idle workers. This is a concrete *possible*
  negative case, not proof that it happened in the pilot.
* The max of two timescales may delay recovery after a transient; the
  source-pinned Peak estimator uses state-mutating zero-decay reads. Their
  different dynamics need raw-level temporal/replica evidence to attribute p95.
* WSL resource competition, fixed run order, exploration and sampling noise
  remain live alternatives. The six violations alone do not determine the
  cause of the p95 gap. No core-code regression or broken formula was
  established by examining this summary and routing code.

**Critical interpretation:** the existing age_changes_winner diagnostic
has *different* meaning for default DAE and DAE/no_age. For default, it
indicates an observed **single-decision** change compared with a no-age score.
For no_age, it indicates a **hypothetical** difference *if age were enabled*;
that run did not route based on age. Neither represents the future queue/latency
trajectory of a counterfactual policy. Do not total them as equivalent actual
age-driven choices.

## Offline follow-up (does not start or change the load)

First run the existing full immutable/observed-run verifier on each retained run.
Then run the new **read-only descriptive** diagnostic separately on all three
raw directories. These offsets are from the generator/client clock; do not
compare directly with router process offsets.

~~~sh
python -m analysis.pilot_forensics --input /path/to/dae-run --start-s 90 --end-s 150 --slo-ms 100 > /path/to/new-dae-diagnostic.json
python -m analysis.pilot_forensics --input /path/to/no-age-run --start-s 90 --end-s 150 --slo-ms 100 > /path/to/new-noage-diagnostic.json
python -m analysis.pilot_forensics --input /path/to/peak-run --start-s 90 --end-s 150 --slo-ms 100 > /path/to/new-peak-diagnostic.json
~~~

Window [90s,150s) = 60s warmup + first 30s healthy measurement + first
60s after fault. Use [90s,95s) for the registered 5s early window.
The CLI joins hashed client/router events by request_id, checks config/raw
SHA256 against the execution receipt and outputs per-replica p50/p95/p99,
error/SLO counts, exploration and DAE age decision flags. It never modifies
raw and never raises research/precision eligibility. It is not a replacement
for the full integrity or scientific verifier. A difference in p95 conditional
on selected replica/age flag is **association, not a causal effect**.

Next inspect physical queue/service durations and inflight at the same
descriptive windows; compare DAE healthy-replica tail against Peak and no_age
without averaging p95 across replicas. If only DAE's age-changed decisions
coincide with increased healthy-replica queueing, run a separate *registered*
mechanism study after verifying host/precision conditions.

## Decision

Do not alter beta/tau, quietly extend the H1 window, weaken the SLO, or call
this one sequential seed block confirmatory. Keep the negative/uncertain result
and finish the predeclared pilot + matched independent blocks before any
new-formula tuning. No main-series workload is authorized by this review.
