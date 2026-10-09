package routing_test

import (
	"context"
	"errors"
	"runtime"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type fakeClock struct{ nanos atomic.Int64 }

func (c *fakeClock) Now() time.Time {
	return time.Unix(1700000000, 0).Add(time.Duration(c.nanos.Load()))
}
func (c *fakeClock) add(d time.Duration) { c.nanos.Add(int64(d)) }

func newBalancer(t *testing.T, cap int) (*routing.Balancer, *fakeClock) {
	t.Helper()
	clock := &fakeClock{}
	c := routing.DefaultConfig(routing.RoundRobin)
	c.MaxInflight = cap
	b, err := routing.New(c, []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}}, routing.Options{Clock: clock, RoutingSeed: 42})
	if err != nil {
		t.Fatal(err)
	}
	return b, clock
}

func TestLifecycleOwnershipAndInvalidOutcome(t *testing.T) {
	b, clock := newBalancer(t, 2)
	other, _ := newBalancer(t, 2)
	l, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if l.ReplicaID() != "a" {
		t.Fatal(l.ReplicaID())
	}
	for _, candidate := range []*routing.Lease{nil, l} {
		if _, err := other.Complete(candidate, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrForeignLease) {
			t.Fatal(err)
		}
	}
	copyOfLease := *l
	if _, err := b.Complete(&copyOfLease, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrForeignLease) {
		t.Fatal(err)
	}
	if _, err := b.Complete(l, routing.Outcome{Kind: routing.Success}); !errors.Is(err, routing.ErrInvalidOutcome) {
		t.Fatal(err)
	}
	if b.Snapshot().Inflight != 1 {
		t.Fatal("invalid outcome consumed lease")
	}
	clock.add(12 * time.Millisecond)
	receipt, err := b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success})
	if err != nil || !receipt.Eligible || receipt.FeedbackDuration != 12*time.Millisecond {
		t.Fatal(receipt, err)
	}
	if _, err = b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrAlreadyCompleted) {
		t.Fatal(err)
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("not drained")
	}
}

func TestCapNoHealthyAndEpochs(t *testing.T) {
	b, clock := newBalancer(t, 1)
	l, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if _, err = b.Pick(); !errors.Is(err, routing.ErrOverloaded) {
		t.Fatal(err)
	}
	clock.add(50 * time.Millisecond)
	if err = b.SetAvailable("a", false); err != nil {
		t.Fatal(err)
	}
	if err = b.SetAvailable("a", false); err != nil {
		t.Fatal(err)
	}
	if err = b.SetAvailable("a", true); err != nil {
		t.Fatal(err)
	}
	s := b.Snapshot()
	if s.Replicas[0].Epoch != 2 || s.Replicas[0].Inflight != 1 || s.Replicas[0].OldestAge != 50*time.Millisecond {
		t.Fatal(s)
	}
	r, err := b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.UpstreamFailure})
	if err != nil || r.Eligible || r.ReservationEpoch != 0 || r.CurrentEpoch != 2 {
		t.Fatal(r, err)
	}
	if err = b.SetAvailable("missing", false); !errors.Is(err, routing.ErrUnknownReplica) {
		t.Fatal(err)
	}
	_ = b.SetAvailable("a", false)
	_ = b.SetAvailable("b", false)
	if _, err = b.Pick(); !errors.Is(err, routing.ErrNoHealthy) {
		t.Fatal(err)
	}
}

func TestClockFailureReleasesOnlyValidCompletion(t *testing.T) {
	b, clock := newBalancer(t, 2)
	clock.add(time.Second)
	l, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.add(-2 * time.Second)
	if _, err = b.Pick(); !errors.Is(err, routing.ErrClock) {
		t.Fatal(err)
	}
	if b.Snapshot().Inflight != 1 {
		t.Fatal("failed Pick reserved")
	}
	r, err := b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success})
	if !errors.Is(err, routing.ErrClock) || r.Eligible || b.Snapshot().Inflight != 0 {
		t.Fatal(r, err)
	}
	if _, err = b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrAlreadyCompleted) {
		t.Fatal(err)
	}
}

func TestCloseTimeoutAndConcurrentDrain(t *testing.T) {
	b, _ := newBalancer(t, 2)
	l, _ := b.Pick()
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := b.Close(ctx); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	if _, err := b.Pick(); !errors.Is(err, routing.ErrClosed) {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- b.Close(context.Background()) }()
	if _, err := b.Complete(l, routing.Outcome{Kind: routing.NotSent}); err != nil {
		t.Fatal(err)
	}
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("Close did not drain")
	}
	if err := b.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestConcurrentCompleteHasOneWinner(t *testing.T) {
	b, _ := newBalancer(t, 1)
	l, _ := b.Pick()
	var wg sync.WaitGroup
	var winners atomic.Int64
	for i := 0; i < 100; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := b.Complete(l, routing.Outcome{Kind: routing.ClientCancel})
			if err == nil {
				winners.Add(1)
			} else if !errors.Is(err, routing.ErrAlreadyCompleted) {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if winners.Load() != 1 || b.Snapshot().Inflight != 0 {
		t.Fatal(winners.Load(), b.Snapshot())
	}
}

func TestStressAndSnapshotCopies(t *testing.T) {
	b, _ := newBalancer(t, 4096)
	var wg sync.WaitGroup
	for i := 0; i < 64; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 200; j++ {
				l, err := b.Pick()
				if err != nil {
					t.Error(err)
					return
				}
				s := b.Snapshot()
				s.Replicas[0].Available = false
				runtime.Gosched()
				if _, err = b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success}); err != nil {
					t.Error(err)
					return
				}
			}
		}()
	}
	wg.Wait()
	s := b.Snapshot()
	if s.Inflight != 0 || !s.Replicas[0].Available || s.Replicas[0].OldestAge != 0 {
		t.Fatal(s)
	}
}

func TestConfigAndReplicaInputCopied(t *testing.T) {
	config := routing.DefaultConfig(routing.RoundRobin)
	replicas := []routing.Replica{{ID: "a", InitiallyAvailable: true}}
	b, err := routing.New(config, replicas, routing.Options{})
	if err != nil {
		t.Fatal(err)
	}
	replicas[0].ID = "other"
	config.MaxInflight = 0
	l, err := b.Pick()
	if err != nil || l.ReplicaID() != "a" {
		t.Fatal(l, err)
	}
	_, _ = b.Complete(l, routing.Outcome{Kind: routing.NotSent})
	for _, rs := range [][]routing.Replica{nil, {{ID: ""}}, {{ID: "x"}, {ID: "x"}}} {
		if _, err := routing.New(routing.DefaultConfig(routing.RoundRobin), rs, routing.Options{}); !errors.Is(err, routing.ErrInvalidConfig) {
			t.Fatal(err)
		}
	}
}

type zeroClock struct{}

func (zeroClock) Now() time.Time { return time.Time{} }

func TestZeroClockAndConcurrentHealthAccounting(t *testing.T) {
	if _, err := routing.New(routing.DefaultConfig(routing.RoundRobin), []routing.Replica{{ID: "a"}}, routing.Options{Clock: zeroClock{}}); !errors.Is(err, routing.ErrClock) {
		t.Fatal(err)
	}
	b, _ := newBalancer(t, 4096)
	var wg sync.WaitGroup
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 0; i < 1000; i++ {
			_ = b.SetAvailable("a", false)
			_ = b.SetAvailable("a", true)
		}
	}()
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 1000; j++ {
				l, err := b.Pick()
				if err != nil {
					t.Error(err)
					return
				}
				if _, err := b.Complete(l, routing.Outcome{Attempted: true, Kind: routing.Success}); err != nil {
					t.Error(err)
					return
				}
			}
		}()
	}
	wg.Wait()
	if s := b.Snapshot(); s.Inflight != 0 || s.Replicas[0].Epoch != 2000 {
		t.Fatal(s)
	}
}
