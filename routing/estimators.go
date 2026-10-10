package routing

import (
	"math"
	"time"
)

// Peak cold penalty is Finagle's Long.MaxValue >> 16 in nanoseconds,
// converted to seconds. It is an artificial score, not a measured duration.
const peakColdPenaltySeconds = float64(int64(1<<63-1)>>16) / float64(time.Second)

type estimatorState struct {
	ewma, peak, fast, slow float64
	updatedAt              time.Time
	peakInitialized        bool
}

func (b *Balancer) resetEstimatorLocked(s *replicaState, now time.Time) {
	s.estimator = estimatorState{}
	switch b.config.PolicyID {
	case P2CEWMA:
		s.estimator.ewma = b.config.EWMA.Prior.Seconds()
		s.estimator.updatedAt = now
	case P2CPeakEWMA:
		s.estimator.updatedAt = now
	case P2CDAE:
		s.estimator.fast = b.config.DAE.Prior.Seconds()
		s.estimator.slow = s.estimator.fast
		s.estimator.updatedAt = now
	}
}

func weighted(value, sample float64, delta, tau time.Duration) float64 {
	w := math.Exp(-float64(delta) / float64(tau))
	return sample*(1-w) + value*w
}

// Source-pinned scalar PeakEwma/Ema semantics. Caller has validated time.
// Peaks reset the EMA history; the first observation takes its exact value.
func (e *estimatorState) observePeak(sample float64, now time.Time, tau time.Duration) {
	if sample > e.peak || !e.peakInitialized {
		e.peak = sample
		e.peakInitialized = true
	} else {
		e.peak = weighted(e.peak, sample, now.Sub(e.updatedAt), tau)
	}
	e.updatedAt = now
}

func (b *Balancer) learnLocked(s *replicaState, outcome Outcome, duration time.Duration, now time.Time) {
	sample := b.config.FeedbackPenalty.Seconds()
	if outcome.Kind == Success {
		sample = duration.Seconds()
	}
	e := &s.estimator
	switch b.config.PolicyID {
	case P2CEWMA:
		if outcome.Kind == Success {
			sample = math.Max(b.config.EWMA.Min.Seconds(), sample)
		}
		e.ewma = weighted(e.ewma, sample, now.Sub(e.updatedAt), b.config.EWMA.Tau)
		e.updatedAt = now
	case P2CPeakEWMA:
		e.observePeak(sample, now, b.config.Peak.Tau)
	case P2CDAE:
		if outcome.Kind == Success {
			sample = math.Max(b.config.DAE.Min.Seconds(), sample)
		}
		delta := now.Sub(e.updatedAt)
		e.fast = weighted(e.fast, sample, delta, b.config.DAE.TauFast)
		e.slow = weighted(e.slow, sample, delta, b.config.DAE.TauSlow)
		e.updatedAt = now
	}
}

// Exactly one state-mutating Peak observation for each decision candidate.
func (b *Balancer) latencyScoreLocked(s *replicaState, now time.Time) float64 {
	if b.config.PolicyID == P2CEWMA {
		return float64(s.inflight+1) * math.Max(b.config.EWMA.Min.Seconds(), s.estimator.ewma)
	}
	if b.config.PolicyID == P2CDAE {
		base := math.Max(b.config.DAE.Min.Seconds(), math.Max(s.estimator.fast, s.estimator.slow))
		age := b.ageScoreLocked(s, now, b.config.DAE.Beta)
		return float64(s.inflight+1) * math.Max(base, age)
	}
	s.estimator.observePeak(0, now, b.config.Peak.Tau)
	score := float64(s.inflight+1) * s.estimator.peak
	if s.estimator.peak == 0 && s.inflight != 0 {
		score = peakColdPenaltySeconds + float64(s.inflight)*1e-9
	}
	if b.config.Peak.Beta > 0 {
		score = math.Max(score, float64(s.inflight+1)*b.ageScoreLocked(s, now, b.config.Peak.Beta))
	}
	return score
}

func (b *Balancer) ageScoreLocked(s *replicaState, now time.Time, beta float64) float64 {
	if s.head == nil || beta == 0 {
		return 0
	}
	age := now.Sub(s.head.lease.reservedAt)
	if age > b.config.FeedbackPenalty {
		age = b.config.FeedbackPenalty
	}
	return beta * age.Seconds()
}

func (b *Balancer) selectLatencyLocked(now time.Time, d *Decision) *replicaState {
	epsilon := 0.0
	if b.config.PolicyID == P2CEWMA {
		epsilon = b.config.EWMA.Epsilon
	} else if b.config.PolicyID == P2CPeakEWMA {
		epsilon = b.config.Peak.Epsilon
	} else {
		epsilon = b.config.DAE.Epsilon
	}
	if epsilon > 0 && b.rng.Float64() < epsilon {
		d.Reason = ExplorationSelection
		return b.healthy[b.rng.IntN(len(b.healthy))]
	}
	if len(b.healthy) == 1 {
		s := b.healthy[0]
		d.ScoreSeconds = b.latencyScoreLocked(s, now)
		d.ScoreKnown = true
		return s
	}
	a, c := b.pairLocked()
	aScore := b.latencyScoreLocked(a, now)
	cScore := b.latencyScoreLocked(c, now)
	// One unconditional core coin serves actual and virtual winners. Turning
	// observation on/off never changes draws or invokes another Peak Get.
	tie := b.rng.IntN(2)
	actual := pairWinner(aScore, cScore, tie)
	aHyp, cHyp := aScore, cScore
	if b.config.PolicyID == P2CDAE {
		beta := b.config.DAE.Beta
		if b.config.Variant == NoAge {
			beta = .5
		}
		aBase := math.Max(b.config.DAE.Min.Seconds(), math.Max(a.estimator.fast, a.estimator.slow))
		cBase := math.Max(b.config.DAE.Min.Seconds(), math.Max(c.estimator.fast, c.estimator.slow))
		aAge, cAge := b.ageScoreLocked(a, now, beta), b.ageScoreLocked(c, now, beta)
		d.AgeActive = aAge > aBase || cAge > cBase
		if b.config.Variant == NoAge {
			aHyp, cHyp = float64(a.inflight+1)*math.Max(aBase, aAge), float64(c.inflight+1)*math.Max(cBase, cAge)
		} else {
			aHyp, cHyp = float64(a.inflight+1)*aBase, float64(c.inflight+1)*cBase
		}
	}
	hypothetical := pairWinner(aHyp, cHyp, tie)
	d.Candidates = [2]Candidate{candidate(a, now, aScore, aHyp), candidate(c, now, cScore, cHyp)}
	d.CandidateCount, d.ScoreKnown = 2, true
	d.ScoreSeconds = d.Candidates[actual].ScoreSeconds
	d.HypotheticalWinner = d.Candidates[hypothetical].ReplicaID
	d.AgeChangesWinner = b.config.PolicyID == P2CDAE && actual != hypothetical
	if actual == 0 {
		return a
	}
	return c
}
