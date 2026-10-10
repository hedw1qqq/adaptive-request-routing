package health

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time          { c.mu.Lock(); defer c.mu.Unlock(); return c.now }
func (c *fakeClock) advance(d time.Duration) { c.mu.Lock(); c.now = c.now.Add(d); c.mu.Unlock() }
func setup(t *testing.T) (*Manager, *routing.Balancer, *fakeClock) {
	t.Helper()
	clock := &fakeClock{now: time.Unix(100, 0)}
	b, err := routing.New(routing.DefaultConfig(routing.RoundRobin), []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	m, err := New(DefaultConfig(), b, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		if err := m.Close(ctx); err != nil {
			t.Error(err)
		}
	})
	return m, b, clock
}
func probe(t *testing.T, m *Manager, success bool) {
	t.Helper()
	p, err := m.BeginProbe("a")
	if err != nil {
		t.Fatal(err)
	}
	if err := m.FinishProbe(p, success); err != nil {
		t.Fatal(err)
	}
}
func finish(t *testing.T, m *Manager, kind routing.OutcomeKind) {
	t.Helper()
	l, err := m.Pick()
	if err != nil {
		t.Fatal(err)
	}
	o := routing.Outcome{Kind: kind, Attempted: kind != routing.NotSent}
	if _, err := m.Complete(l, o); err != nil {
		t.Fatal(err)
	}
}
func row(m *Manager) State { return m.States()[0] }

func TestIndependentStreaksCooldownAndRecovery(t *testing.T) {
	m, b, c := setup(t)
	probe(t, m, false)
	probe(t, m, false)
	finish(t, m, routing.Success) // does not reset active failures
	finish(t, m, routing.TransportError)
	finish(t, m, routing.Deadline)
	probe(t, m, true) // does not reset passive failures
	if s := row(m); s.ActiveFailures != 0 || s.PassiveFailures != 2 || !s.Available {
		t.Fatal(s)
	}
	finish(t, m, routing.QueueFull)
	finish(t, m, routing.ClientCancel)
	finish(t, m, routing.NotSent)
	if s := row(m); s.PassiveFailures != 2 {
		t.Fatal("excluded outcome changed streak", s)
	}
	finish(t, m, routing.UpstreamFailure)
	if s := row(m); s.Available || s.Epoch != 1 {
		t.Fatal(s)
	}
	if _, err := m.Pick(); !errors.Is(err, routing.ErrNoHealthy) {
		t.Fatal(err)
	}
	probe(t, m, true)
	probe(t, m, true)
	if s := row(m); s.RecoverySuccesses != 0 || s.Available {
		t.Fatal("recovery accumulated before cooldown", s)
	}
	c.advance(2 * time.Second)
	probe(t, m, true)
	if s := row(m); s.Available || s.RecoverySuccesses != 1 {
		t.Fatal(s)
	}
	probe(t, m, false)
	probe(t, m, true)
	probe(t, m, true)
	if s := row(m); !s.Available || s.Epoch != 2 || s.ActiveFailures != 0 || s.PassiveFailures != 0 {
		t.Fatal(s)
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("health/probe accounting leak")
	}
}

func TestOldCompletionAndProbeCannotChangeNewEpoch(t *testing.T) {
	m, b, c := setup(t)
	late, err := m.Pick()
	if err != nil {
		t.Fatal(err)
	}
	oldProbe, err := m.BeginProbe("a")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := m.BeginProbe("a"); !errors.Is(err, ErrProbePending) {
		t.Fatal(err)
	}
	for i := 0; i < 3; i++ {
		finish(t, m, routing.TransportError)
	}
	if err := m.FinishProbe(oldProbe, true); err != nil {
		t.Fatal(err)
	}
	if err := m.FinishProbe(oldProbe, false); !errors.Is(err, ErrProbeToken) {
		t.Fatal(err)
	}
	c.advance(2 * time.Second)
	probe(t, m, true)
	probe(t, m, true)
	finish(t, m, routing.TransportError)
	before := row(m)
	receipt, err := m.Complete(late, routing.Outcome{Kind: routing.Success, Attempted: true})
	if err != nil || receipt.Eligible {
		t.Fatal(receipt, err)
	}
	if after := row(m); after.PassiveFailures != before.PassiveFailures || after.Epoch != 2 {
		t.Fatal("late success reset new failures", after)
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("old lease did not drain")
	}
}

func TestActiveFailuresForeignProbeAndCloseDrain(t *testing.T) {
	m, _, _ := setup(t)
	other, _, _ := setup(t)
	p, err := m.BeginProbe("a")
	if err != nil {
		t.Fatal(err)
	}
	copy := *p
	if err := m.FinishProbe(&copy, false); !errors.Is(err, ErrProbeToken) {
		t.Fatal(err)
	}
	if err := other.FinishProbe(p, false); !errors.Is(err, ErrProbeToken) {
		t.Fatal(err)
	}
	if err := m.FinishProbe(p, false); err != nil {
		t.Fatal(err)
	}
	probe(t, m, false)
	probe(t, m, false)
	if row(m).Available {
		t.Fatal("three active failures did not eject")
	}
	if _, err := m.BeginProbe("unknown"); !errors.Is(err, routing.ErrUnknownReplica) {
		t.Fatal(err)
	}
}
