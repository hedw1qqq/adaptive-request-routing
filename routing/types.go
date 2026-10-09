package routing

import "time"

type ReplicaID string

type Replica struct {
	ID                 ReplicaID
	InitiallyAvailable bool
}

// Clock must be fast, monotonic, and must not call back into a Balancer.
type Clock interface{ Now() time.Time }

type Options struct {
	RoutingSeed uint64
	Clock       Clock
}

type OutcomeKind string

const (
	Success         OutcomeKind = "success"
	UpstreamFailure OutcomeKind = "upstream_failure"
	QueueFull       OutcomeKind = "queue_full"
	TransportError  OutcomeKind = "transport_error"
	Deadline        OutcomeKind = "deadline"
	ClientCancel    OutcomeKind = "client_cancel"
	InvalidResponse OutcomeKind = "invalid_response"
	NotSent         OutcomeKind = "not_sent"
)

type Outcome struct {
	Attempted bool
	Kind      OutcomeKind
}

func (o Outcome) valid() bool {
	switch o.Kind {
	case NotSent:
		return !o.Attempted
	case ClientCancel:
		return true
	case Success, UpstreamFailure, QueueFull, TransportError, Deadline, InvalidResponse:
		return o.Attempted
	default:
		return false
	}
}

// Completion is an immutable value receipt; Eligible includes epoch/attempt rules.
type Completion struct {
	ReplicaID                      ReplicaID
	ReservationEpoch, CurrentEpoch uint64
	FeedbackDuration               time.Duration
	Eligible                       bool
}

type ReplicaSnapshot struct {
	ID                                                 ReplicaID
	Available                                          bool
	Epoch                                              uint64
	Inflight                                           int
	OldestAge                                          time.Duration
	EWMASeconds, FastSeconds, SlowSeconds, PeakSeconds float64
	EstimatorUpdatedAt                                 time.Time
	PeakInitialized                                    bool
}

// Snapshot contains owned value copies and no live mutable pointers.
type Snapshot struct {
	Closed   bool
	Inflight int
	Replicas []ReplicaSnapshot
}
