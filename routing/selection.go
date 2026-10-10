package routing

import "time"

// Caller holds b.mu and has already checked membership/admission/clock.
func (b *Balancer) selectLocked(now time.Time, d *Decision) *replicaState {
	switch b.config.PolicyID {
	case Random:
		return b.healthy[b.rng.IntN(len(b.healthy))]
	case LeastInflight:
		best := b.healthy[0]
		ties := 1
		for _, s := range b.healthy[1:] {
			if s.inflight < best.inflight {
				best = s
				ties = 1
			} else if s.inflight == best.inflight {
				ties++
				if b.rng.IntN(ties) == 0 {
					best = s
				}
			}
		}
		return best
	case P2CLIF:
		if len(b.healthy) == 1 {
			return b.healthy[0]
		}
		a, c := b.pairLocked()
		if a.inflight < c.inflight {
			return a
		}
		if c.inflight < a.inflight {
			return c
		}
		if b.rng.IntN(2) == 0 {
			return a
		}
		return c
	case RoundRobin:
		index := b.cursor % len(b.healthy)
		b.cursor = (index + 1) % len(b.healthy)
		return b.healthy[index]
	case P2CEWMA, P2CPeakEWMA, P2CDAE:
		return b.selectLatencyLocked(now, d)
	default:
		return nil
	}
}

// Two ordered uniform indices without replacement: exactly two IntN calls,
// no duplicate-retry loop and no full scan. Requires at least two healthy rows.
func (b *Balancer) pairLocked() (*replicaState, *replicaState) {
	first := b.rng.IntN(len(b.healthy))
	second := b.rng.IntN(len(b.healthy) - 1)
	if second >= first {
		second++
	}
	return b.healthy[first], b.healthy[second]
}
