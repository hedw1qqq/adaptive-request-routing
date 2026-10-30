package routing

import (
	"context"
	"testing"
	"time"
)

// Test-build bridge for the external benchmark. It deliberately removes the
// pending-node path, including node ownership checks and oldest-age diagnostics.
// Never use this static P2C-LIF control as a production Balancer replacement.
type e10LeanAccounting struct{ b *Balancer }

// NewE10LeanAccountingForTest is available only in the routing test binary.
// Its fixed P2C-LIF policy and static pool are not a supported public API.
func NewE10LeanAccountingForTest(replicas []Replica, options Options) (*e10LeanAccounting, error) {
	b, err := New(DefaultConfig(P2CLIF), replicas, options)
	if err != nil {
		return nil, err
	}
	return &e10LeanAccounting{b: b}, nil
}

func (c *e10LeanAccounting) Pick() (*Lease, error) {
	b := c.b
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
	d.ReplicaID, d.Epoch, d.InflightBefore = s.id, s.epoch, s.inflight
	l := &Lease{owner: b, replica: s, reservedAt: now, epoch: s.epoch}
	// No pending node allocation, list insertion, or oldestAge read here.
	s.inflight++
	b.inflight++
	b.sequence++
	d.ComputeDuration = time.Since(acquiredAt)
	l.decision = d
	return l, nil
}

func (c *e10LeanAccounting) Complete(l *Lease, outcome Outcome) (Completion, error) {
	b := c.b
	b.mu.Lock()
	defer b.mu.Unlock()
	if l == nil || l.owner != b || l.node != nil {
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
	// No node validation/unlink; owner and exactly-once consumption remain.
	l.completed = true
	s.inflight--
	b.inflight--
	b.signalDrainLocked()
	return r, clockErr
}

func (c *e10LeanAccounting) Snapshot() Snapshot              { return c.b.Snapshot() }
func (c *e10LeanAccounting) Close(ctx context.Context) error { return c.b.Close(ctx) }

type e10ControlClock struct{ now time.Time }

func (c *e10ControlClock) Now() time.Time { return c.now }

func TestE10LeanClockErrorReleasesAndNeverTracksNodes(t *testing.T) {
	clock := &e10ControlClock{now: time.Unix(100, 0)}
	c, err := NewE10LeanAccountingForTest([]Replica{{ID: "a", InitiallyAvailable: true}}, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	lease, err := c.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if lease.node != nil || c.b.replicas[0].head != nil || c.b.replicas[0].tail != nil || c.Snapshot().Inflight != 1 {
		t.Fatal("lean unexpectedly used pending list or lost reservation")
	}
	clock.now = clock.now.Add(-time.Second)
	r, err := c.Complete(lease, Outcome{Attempted: true, Kind: Success})
	if err != ErrClock || r.Eligible || c.Snapshot().Inflight != 0 {
		t.Fatal("broken clock did not release accounting", r, err)
	}
	if err := c.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestE10LeanAdmissionAndSequenceGuards(t *testing.T) {
	c, err := NewE10LeanAccountingForTest([]Replica{{ID: "a", InitiallyAvailable: false}}, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := c.Pick(); err != ErrNoHealthy {
		t.Fatal("all-down admission accepted", err)
	}
	if err := c.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	c, err = NewE10LeanAccountingForTest([]Replica{{ID: "a", InitiallyAvailable: true}}, Options{})
	if err != nil {
		t.Fatal(err)
	}
	c.b.config.MaxInflight = 1
	lease, err := c.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if _, err := c.Pick(); err != ErrOverloaded || c.Snapshot().Inflight != 1 {
		t.Fatal("overload changed reservations", err)
	}
	if _, err := c.Complete(lease, Outcome{Attempted: true, Kind: Success}); err != nil {
		t.Fatal(err)
	}
	c.b.sequence = ^uint64(0)
	if _, err := c.Pick(); err == nil || c.Snapshot().Inflight != 0 {
		t.Fatal("sequence overflow accepted")
	}
	if err := c.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}
