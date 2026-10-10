package routing

import "time"

type SelectionReason string

const (
	PolicySelection      SelectionReason = "policy"
	ExplorationSelection SelectionReason = "explore"
)

// Candidate is a value copy after one score evaluation, before reservation.
// Only the chosen policy's estimator fields are meaningful.
type Candidate struct {
	ReplicaID                                          ReplicaID
	Epoch                                              uint64
	Inflight                                           int
	OldestAge                                          time.Duration
	ScoreSeconds, HypotheticalScoreSeconds             float64
	EWMASeconds, FastSeconds, SlowSeconds, PeakSeconds float64
}

// Decision is an immutable Pick receipt. WaitDuration measures this library's
// mutex wait, not an outer health-manager lock. ComputeDuration includes the
// library decision/accounting work. These system-clock spans are diagnostic.
type Decision struct {
	Sequence                      uint64
	At                            time.Time
	WaitDuration, ComputeDuration time.Duration
	ReplicaID                     ReplicaID
	Epoch                         uint64
	PolicyID                      PolicyID
	Variant                       Variant
	Reason                        SelectionReason
	InflightBefore                int
	OldestAge                     time.Duration
	ScoreSeconds                  float64
	ScoreKnown                    bool
	Candidates                    [2]Candidate
	CandidateCount                int
	HypotheticalWinner            ReplicaID
	AgeActive, AgeChangesWinner   bool
}

// Decision neither reads the clock nor touches RNG or estimator state. It is
// safe concurrently with Complete. A nil receiver returns an empty value.
func (l *Lease) Decision() Decision {
	if l == nil {
		return Decision{}
	}
	return l.decision
}

func oldestAge(s *replicaState, now time.Time) time.Duration {
	if s.head == nil {
		return 0
	}
	return now.Sub(s.head.lease.reservedAt)
}

func candidate(s *replicaState, now time.Time, score, hypothetical float64) Candidate {
	return Candidate{ReplicaID: s.id, Epoch: s.epoch, Inflight: s.inflight, OldestAge: oldestAge(s, now), ScoreSeconds: score, HypotheticalScoreSeconds: hypothetical,
		EWMASeconds: s.estimator.ewma, FastSeconds: s.estimator.fast, SlowSeconds: s.estimator.slow, PeakSeconds: s.estimator.peak}
}

func pairWinner(first, second float64, tie int) int {
	if first < second {
		return 0
	}
	if second < first {
		return 1
	}
	return tie
}
