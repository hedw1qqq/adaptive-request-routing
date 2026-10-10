package routing

import (
	"context"
	"math/rand/v2"
	"strings"
	"sync"
	"time"
)

type systemClock struct{}

func (systemClock) Now() time.Time { return time.Now() }

type replicaState struct {
	id         ReplicaID
	available  bool
	epoch      uint64
	poolIndex  int
	inflight   int
	head, tail *pending
	estimator  estimatorState
}

type pending struct {
	previous, next *pending
	lease          *Lease
}

// Lease is an opaque reservation owned by one Balancer. Keep its pointer;
// copying its value does not create another valid token.
type Lease struct {
	owner      *Balancer
	replica    *replicaState
	reservedAt time.Time
	epoch      uint64
	node       *pending
	completed  bool
	decision   Decision
}

// ReplicaID is immutable and can be read concurrently with Complete.
func (l *Lease) ReplicaID() ReplicaID {
	if l == nil || l.replica == nil {
		return ""
	}
	return l.replica.id
}

// Balancer linearizes all selection, accounting, and availability transitions.
// No network operations, goroutines, or user callbacks are started by it.
type Balancer struct {
	mu            sync.Mutex
	config        Config
	clock         Clock
	lastNow       time.Time
	replicas      []*replicaState
	byID          map[ReplicaID]*replicaState
	healthy       []*replicaState
	rng           *rand.Rand
	cursor        int
	inflight      int
	sequence      uint64
	closed        bool
	drained       chan struct{}
	drainSignaled bool
}

// New checks all input before publishing an independent policy state.
func New(config Config, replicas []Replica, options Options) (*Balancer, error) {
	if err := config.Validate(); err != nil {
		return nil, err
	}
	if len(replicas) == 0 {
		return nil, bad("empty replica set")
	}
	clock := options.Clock
	if clock == nil {
		clock = systemClock{}
	}
	now := clock.Now()
	if now.IsZero() {
		return nil, ErrClock
	}
	b := &Balancer{config: cloneConfig(config), clock: clock, lastNow: now, byID: make(map[ReplicaID]*replicaState, len(replicas)), rng: rand.New(rand.NewPCG(options.RoutingSeed, options.RoutingSeed^0x9e3779b97f4a7c15)), drained: make(chan struct{})}
	for _, r := range replicas {
		if strings.TrimSpace(string(r.ID)) == "" {
			return nil, bad("empty replica ID")
		}
		if _, exists := b.byID[r.ID]; exists {
			return nil, bad("duplicate replica ID")
		}
		s := &replicaState{id: r.ID, available: r.InitiallyAvailable, poolIndex: -1}
		b.resetEstimatorLocked(s, now)
		b.byID[r.ID] = s
		b.replicas = append(b.replicas, s)
		if s.available {
			s.poolIndex = len(b.healthy)
			b.healthy = append(b.healthy, s)
		}
	}
	return b, nil
}

func cloneConfig(c Config) Config {
	if c.EWMA != nil {
		p := *c.EWMA
		c.EWMA = &p
	}
	if c.Peak != nil {
		p := *c.Peak
		c.Peak = &p
	}
	if c.DAE != nil {
		p := *c.DAE
		c.DAE = &p
	}
	return c
}

func (b *Balancer) nowLocked() (time.Time, error) {
	now := b.clock.Now()
	if now.IsZero() || now.Before(b.lastNow) {
		return b.lastNow, ErrClock
	}
	b.lastNow = now
	return now, nil
}

// Pick atomically chooses and reserves a healthy replica before returning.
func (b *Balancer) Pick() (*Lease, error) {
	requestedAt := time.Now()
	b.mu.Lock()
	defer b.mu.Unlock()
	acquiredAt := time.Now()
	if b.closed {
		return nil, ErrClosed
	}
	if len(b.healthy) == 0 {
		return nil, ErrNoHealthy
	}
	if b.inflight >= b.config.MaxInflight {
		return nil, ErrOverloaded
	}
	if b.sequence == ^uint64(0) {
		return nil, bad("reservation sequence exhausted")
	}
	now, err := b.nowLocked()
	if err != nil {
		return nil, err
	}
	d := Decision{Sequence: b.sequence, At: now, WaitDuration: acquiredAt.Sub(requestedAt), PolicyID: b.config.PolicyID, Variant: b.config.Variant, Reason: PolicySelection}
	s := b.selectLocked(now, &d)
	if s == nil {
		return nil, bad("policy implementation not integrated yet")
	}
	d.ReplicaID, d.Epoch, d.InflightBefore, d.OldestAge = s.id, s.epoch, s.inflight, oldestAge(s, now)
	l := &Lease{owner: b, replica: s, reservedAt: now, epoch: s.epoch}
	node := &pending{previous: s.tail, lease: l}
	l.node = node
	if s.tail == nil {
		s.head = node
	} else {
		s.tail.next = node
	}
	s.tail = node
	s.inflight++
	b.inflight++
	b.sequence++
	d.ComputeDuration = time.Since(acquiredAt)
	l.decision = d
	return l, nil
}

// Complete consumes a valid lease exactly once. Invalid outcomes do not consume
// it. A clock error still releases it and never makes its receipt eligible.
func (b *Balancer) Complete(l *Lease, outcome Outcome) (Completion, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if l == nil || l.owner != b || l.node == nil || l.node.lease != l {
		return Completion{}, ErrForeignLease
	}
	if l.completed {
		return Completion{}, ErrAlreadyCompleted
	}
	if !outcome.valid() {
		return Completion{}, ErrInvalidOutcome
	}
	now, clockErr := b.nowLocked()
	s := l.replica
	r := Completion{ReplicaID: s.id, ReservationEpoch: l.epoch, CurrentEpoch: s.epoch}
	if clockErr == nil {
		r.FeedbackDuration = now.Sub(l.reservedAt)
		r.Eligible = l.epoch == s.epoch && outcome.Attempted && outcome.Kind != ClientCancel
	}
	if r.Eligible {
		b.learnLocked(s, outcome, r.FeedbackDuration, now)
	}
	node := l.node
	if node.previous == nil {
		s.head = node.next
	} else {
		node.previous.next = node.next
	}
	if node.next == nil {
		s.tail = node.previous
	} else {
		node.next.previous = node.previous
	}
	node.previous = nil
	node.next = nil
	l.completed = true
	s.inflight--
	b.inflight--
	b.signalDrainLocked()
	return r, clockErr
}

func (b *Balancer) signalDrainLocked() {
	if b.closed && b.inflight == 0 && !b.drainSignaled {
		close(b.drained)
		b.drainSignaled = true
	}
}

// SetAvailable is idempotent; only actual transitions advance an epoch.
// Existing leases remain in accounting until Complete, even across recovery.
func (b *Balancer) SetAvailable(id ReplicaID, available bool) error {
	b.mu.Lock()
	defer b.mu.Unlock()
	s, exists := b.byID[id]
	if !exists {
		return ErrUnknownReplica
	}
	if s.available == available {
		return nil
	}
	now, err := b.nowLocked()
	if err != nil {
		return err
	}
	s.available = available
	s.epoch++
	if available {
		b.resetEstimatorLocked(s, now)
		s.poolIndex = len(b.healthy)
		b.healthy = append(b.healthy, s)
	} else {
		last := len(b.healthy) - 1
		position := s.poolIndex
		b.healthy[position] = b.healthy[last]
		b.healthy[position].poolIndex = position
		b.healthy[last] = nil
		b.healthy = b.healthy[:last]
		s.poolIndex = -1
	}
	return nil
}

// Snapshot is a read-only bounded projection. It neither learns nor advances
// decision timestamps or RNG. A broken caller clock is clamped to last valid time.
func (b *Balancer) Snapshot() Snapshot {
	b.mu.Lock()
	defer b.mu.Unlock()
	now := b.clock.Now()
	if now.IsZero() || now.Before(b.lastNow) {
		now = b.lastNow
	}
	snapshot := Snapshot{Closed: b.closed, Inflight: b.inflight, Replicas: make([]ReplicaSnapshot, len(b.replicas))}
	for i, s := range b.replicas {
		row := ReplicaSnapshot{ID: s.id, Available: s.available, Epoch: s.epoch, Inflight: s.inflight}
		row.EWMASeconds = s.estimator.ewma
		row.FastSeconds = s.estimator.fast
		row.SlowSeconds = s.estimator.slow
		row.PeakSeconds = s.estimator.peak
		row.PeakInitialized = s.estimator.peakInitialized
		row.EstimatorUpdatedAt = s.estimator.updatedAt
		if s.head != nil {
			row.OldestAge = now.Sub(s.head.lease.reservedAt)
		}
		snapshot.Replicas[i] = row
	}
	return snapshot
}

// Close immediately prevents new reservations, then waits outside the lock.
// Timeout preserves all outstanding obligations; Complete remains available.
func (b *Balancer) Close(ctx context.Context) error {
	b.mu.Lock()
	b.closed = true
	b.signalDrainLocked()
	drained := b.drained
	b.mu.Unlock()
	select {
	case <-drained:
		return nil
	default:
	}
	select {
	case <-drained:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}
