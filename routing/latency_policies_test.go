package routing_test

import (
	"context"
	"errors"
	"math"
	"reflect"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func newLatencyPolicy(t *testing.T, c routing.Config, replicas []routing.Replica) (*routing.Balancer, *fakeClock) {
	t.Helper()
	clock := &fakeClock{}
	b, err := routing.New(c, replicas, routing.Options{Clock: clock, RoutingSeed: 42})
	if err != nil {
		t.Fatal(err)
	}
	return b, clock
}

func near(t *testing.T, got, want float64) {
	t.Helper()
	if math.IsNaN(got) || math.IsInf(got, 0) || math.Abs(got-want) > 1e-12*math.Max(1, math.Abs(want)) {
		t.Fatalf("got %.17g, want %.17g", got, want)
	}
}

func mustPick(t *testing.T, b *routing.Balancer) *routing.Lease {
	t.Helper()
	lease, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	return lease
}

func mustComplete(t *testing.T, b *routing.Balancer, lease *routing.Lease, kind routing.OutcomeKind) routing.Completion {
	t.Helper()
	receipt, err := b.Complete(lease, routing.Outcome{Attempted: kind != routing.NotSent, Kind: kind})
	if err != nil {
		t.Fatal(err)
	}
	return receipt
}

func TestEWMACompletionOnlyTrace(t *testing.T) {
	c := routing.DefaultConfig(routing.P2CEWMA)
	c.EWMA.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	near(t, b.Snapshot().Replicas[0].EWMASeconds, .010)
	lease := mustPick(t, b)
	clock.add(2 * time.Second)
	mustComplete(t, b, lease, routing.Success)
	// Independent literal: .010*exp(-1) + 2*(1-exp(-1)).
	near(t, b.Snapshot().Replicas[0].EWMASeconds, 1.2679199120688296)
	before := b.Snapshot().Replicas[0]
	clock.add(5 * time.Second)
	lease = mustPick(t, b)
	after := b.Snapshot().Replicas[0]
	near(t, after.EWMASeconds, before.EWMASeconds)
	if !after.EstimatorUpdatedAt.Equal(before.EstimatorUpdatedAt) {
		t.Fatal("EWMA learned on decision")
	}
	mustComplete(t, b, lease, routing.NotSent)
}

func TestPeakSourceTraceAndSnapshot(t *testing.T) {
	c := routing.DefaultConfig(routing.P2CPeakEWMA)
	c.Peak.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	cold := b.Snapshot().Replicas[0]
	if cold.PeakInitialized || cold.PeakSeconds != 0 {
		t.Fatal(cold)
	}
	lease := mustPick(t, b)
	clock.add(10 * time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	near(t, b.Snapshot().Replicas[0].PeakSeconds, .010)
	clock.add(5 * time.Second)
	before := b.Snapshot().Replicas[0]
	for i := 0; i < 20; i++ {
		if !reflect.DeepEqual(before, b.Snapshot().Replicas[0]) {
			t.Fatal("Snapshot changed metric")
		}
	}
	lease = mustPick(t, b)
	// Source Get observes zero once at t+5s.
	near(t, b.Snapshot().Replicas[0].PeakSeconds, .0036787944117144233)
	clock.add(5 * time.Second)
	another := mustPick(t, b)
	clock.add(2 * time.Millisecond)
	mustComplete(t, b, another, routing.Success)
	// Last Get first decayed e below 2ms: the completion is now a peak.
	near(t, b.Snapshot().Replicas[0].PeakSeconds, .002)
	mustComplete(t, b, lease, routing.NotSent)
	lease = mustPick(t, b)
	clock.add(20 * time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	near(t, b.Snapshot().Replicas[0].PeakSeconds, .020)
	// Same-timestamp zero successful completion has no floor or elapsed weight.
	lease = mustPick(t, b)
	mustComplete(t, b, lease, routing.Success)
	near(t, b.Snapshot().Replicas[0].PeakSeconds, .020)
}

func TestPeakColdOccupiedAndExplorationNoRead(t *testing.T) {
	c := routing.DefaultConfig(routing.P2CPeakEWMA)
	c.Peak.Epsilon = 0
	b, _ := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}})
	first, second := mustPick(t, b), mustPick(t, b)
	if first.ReplicaID() == second.ReplicaID() {
		t.Fatal("cold occupied host beat idle host")
	}
	mustComplete(t, b, first, routing.NotSent)
	mustComplete(t, b, second, routing.NotSent)
	c.Peak.Epsilon = 1
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	lease := mustPick(t, b)
	if b.Snapshot().Replicas[0].PeakInitialized {
		t.Fatal("uniform branch read Peak")
	}
	clock.add(10 * time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	before := b.Snapshot().Replicas[0]
	clock.add(5 * time.Second)
	lease = mustPick(t, b)
	after := b.Snapshot().Replicas[0]
	if after.PeakSeconds != before.PeakSeconds || !after.EstimatorUpdatedAt.Equal(before.EstimatorUpdatedAt) {
		t.Fatal("exploration performed Get")
	}
	mustComplete(t, b, lease, routing.NotSent)
}

func TestLatencyEpochResetAndLateFeedback(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		t.Run(string(policy), func(t *testing.T) {
			c := routing.DefaultConfig(policy)
			b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
			old := mustPick(t, b)
			clock.add(100 * time.Millisecond)
			if err := b.SetAvailable("a", false); err != nil {
				t.Fatal(err)
			}
			if err := b.SetAvailable("a", true); err != nil {
				t.Fatal(err)
			}
			reset := b.Snapshot().Replicas[0]
			if reset.Inflight != 1 || reset.OldestAge != 100*time.Millisecond || reset.Epoch != 2 || !reset.EstimatorUpdatedAt.Equal(clock.Now()) {
				t.Fatal(reset)
			}
			if policy == routing.P2CEWMA {
				near(t, reset.EWMASeconds, .010)
			} else if policy == routing.P2CDAE {
				near(t, reset.FastSeconds, .010)
				near(t, reset.SlowSeconds, .010)
			} else if reset.PeakInitialized || reset.PeakSeconds != 0 {
				t.Fatal(reset)
			}
			clock.add(time.Second)
			receipt := mustComplete(t, b, old, routing.UpstreamFailure)
			if receipt.Eligible {
				t.Fatal("old epoch learned")
			}
			after := b.Snapshot().Replicas[0]
			if after.EWMASeconds != reset.EWMASeconds || after.FastSeconds != reset.FastSeconds || after.SlowSeconds != reset.SlowSeconds || after.PeakSeconds != reset.PeakSeconds || after.PeakInitialized != reset.PeakInitialized || !after.EstimatorUpdatedAt.Equal(reset.EstimatorUpdatedAt) || after.Inflight != 0 {
				t.Fatal(after)
			}
		})
	}
}

func TestLatencyPenaltyAndIneligibleFeedback(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		for _, kind := range []routing.OutcomeKind{routing.Success, routing.UpstreamFailure, routing.QueueFull, routing.TransportError, routing.Deadline, routing.InvalidResponse, routing.ClientCancel, routing.NotSent} {
			t.Run(string(policy)+"/"+string(kind), func(t *testing.T) {
				c := routing.DefaultConfig(policy)
				if c.EWMA != nil {
					c.EWMA.Tau = 10 * time.Millisecond
					c.EWMA.Epsilon = 1
				} else if c.Peak != nil {
					c.Peak.Epsilon = 1
				} else {
					c.DAE.TauFast = 10 * time.Millisecond
					c.DAE.TauSlow = 10 * time.Millisecond
					c.DAE.Epsilon = 1
				}
				b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
				lease := mustPick(t, b)
				before := b.Snapshot().Replicas[0]
				clock.add(10 * time.Millisecond)
				receipt := mustComplete(t, b, lease, kind)
				after := b.Snapshot().Replicas[0]
				if after.Inflight != 0 {
					t.Fatal(after)
				}
				if kind == routing.ClientCancel || kind == routing.NotSent {
					if receipt.Eligible || after.EWMASeconds != before.EWMASeconds || after.FastSeconds != before.FastSeconds || after.SlowSeconds != before.SlowSeconds || after.PeakSeconds != before.PeakSeconds || after.PeakInitialized != before.PeakInitialized || !after.EstimatorUpdatedAt.Equal(before.EstimatorUpdatedAt) {
						t.Fatal("ineligible feedback learned", receipt, after)
					}
				} else {
					if !receipt.Eligible {
						t.Fatal(receipt)
					}
					want := 2.0
					if kind == routing.Success {
						want = .010
					}
					if policy != routing.P2CPeakEWMA {
						if kind != routing.Success {
							want = 1.2679199120688296
						}
						if policy == routing.P2CEWMA {
							near(t, after.EWMASeconds, want)
						} else {
							near(t, after.FastSeconds, want)
							near(t, after.SlowSeconds, want)
						}
					} else {
						near(t, after.PeakSeconds, want)
					}
				}
			})
		}
	}
}

func TestLatencySuccessFloorExcludesPeak(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		c := routing.DefaultConfig(policy)
		if c.Peak != nil {
			c.Peak.Epsilon = 1
		} else if c.EWMA != nil {
			c.EWMA.Epsilon = 1
		} else {
			c.DAE.Epsilon = 1
			c.DAE.TauFast, c.DAE.TauSlow = 2*time.Second, 2*time.Second
		}
		b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
		clock.add(2 * time.Second)
		lease := mustPick(t, b)
		receipt := mustComplete(t, b, lease, routing.Success)
		if receipt.FeedbackDuration != 0 {
			t.Fatal(receipt)
		}
		s := b.Snapshot().Replicas[0]
		if policy == routing.P2CPeakEWMA {
			if s.PeakSeconds != 0 || !s.PeakInitialized {
				t.Fatal(s)
			}
		} else if policy == routing.P2CEWMA {
			near(t, s.EWMASeconds, .003679426532273252)
		} else {
			near(t, s.FastSeconds, .003679426532273252)
			near(t, s.SlowSeconds, .003679426532273252)
		}
	}
}

func TestLatencySnapshotPreservesDecisions(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		c := routing.DefaultConfig(policy)
		replicas := []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}, {ID: "c", InitiallyAvailable: true}}
		a, ac := newLatencyPolicy(t, c, replicas)
		b, bc := newLatencyPolicy(t, c, replicas)
		for i := 0; i < 200; i++ {
			ac.add(10 * time.Millisecond)
			bc.add(10 * time.Millisecond)
			before := a.Snapshot()
			for j := 0; j < 5; j++ {
				if !reflect.DeepEqual(before, a.Snapshot()) {
					t.Fatal("snapshot changed state")
				}
			}
			al, bl := mustPick(t, a), mustPick(t, b)
			if al.ReplicaID() != bl.ReplicaID() {
				t.Fatal("observer changed RNG/selection")
			}
			ac.add(3 * time.Millisecond)
			bc.add(3 * time.Millisecond)
			mustComplete(t, a, al, routing.Success)
			mustComplete(t, b, bl, routing.Success)
			if !reflect.DeepEqual(a.Snapshot(), b.Snapshot()) {
				t.Fatal("observer changed metric state")
			}
		}
	}
}

func TestLatencyClockFailureReleasesWithoutLearning(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		b, clock := newLatencyPolicy(t, routing.DefaultConfig(policy), []routing.Replica{{ID: "a", InitiallyAvailable: true}})
		lease := mustPick(t, b)
		before := b.Snapshot().Replicas[0]
		clock.add(-time.Nanosecond)
		receipt, err := b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success})
		if !errors.Is(err, routing.ErrClock) || receipt.Eligible {
			t.Fatal(receipt, err)
		}
		after := b.Snapshot().Replicas[0]
		if after.Inflight != 0 || after.EWMASeconds != before.EWMASeconds || after.FastSeconds != before.FastSeconds || after.SlowSeconds != before.SlowSeconds || after.PeakSeconds != before.PeakSeconds || !after.EstimatorUpdatedAt.Equal(before.EstimatorUpdatedAt) {
			t.Fatal(after)
		}
	}
}

func TestLatencyConcurrentLifecycle(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		t.Run(string(policy), func(t *testing.T) {
			b, clock := newLatencyPolicy(t, routing.DefaultConfig(policy), []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}})
			var wg sync.WaitGroup
			for worker := 0; worker < 16; worker++ {
				wg.Add(1)
				go func() {
					defer wg.Done()
					for i := 0; i < 100; i++ {
						lease, err := b.Pick()
						if err != nil {
							t.Error(err)
							return
						}
						clock.add(time.Microsecond)
						kind := routing.Success
						if i%3 == 0 {
							kind = routing.QueueFull
						}
						receipt, err := b.Complete(lease, routing.Outcome{Attempted: true, Kind: kind})
						if err != nil || !receipt.Eligible {
							t.Error(receipt, err)
							return
						}
						s := b.Snapshot()
						for _, r := range s.Replicas {
							if r.Inflight < 0 || math.IsNaN(r.EWMASeconds) || math.IsNaN(r.PeakSeconds) {
								t.Error(r)
								return
							}
						}
					}
				}()
			}
			wg.Wait()
			if b.Snapshot().Inflight != 0 {
				t.Fatal("reservations leaked")
			}
			if err := b.Close(context.Background()); err != nil {
				t.Fatal(err)
			}
		})
	}
}
