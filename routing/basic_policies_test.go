package routing_test

import (
	"context"
	"errors"
	"reflect"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func basic(t *testing.T, policy routing.PolicyID, seed uint64) *routing.Balancer {
	t.Helper()
	replicas := []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}, {ID: "c", InitiallyAvailable: true}, {ID: "d", InitiallyAvailable: true}}
	b, err := routing.New(routing.DefaultConfig(policy), replicas, routing.Options{RoutingSeed: seed, Clock: &fakeClock{}})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if err := b.Close(context.Background()); err != nil {
			t.Error(err)
		}
	})
	return b
}
func draw(t *testing.T, b *routing.Balancer) routing.ReplicaID {
	t.Helper()
	l, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	id := l.ReplicaID()
	if _, err := b.Complete(l, routing.Outcome{Kind: routing.NotSent}); err != nil {
		t.Fatal(err)
	}
	return id
}
func TestRoundRobinExactSequenceAndStaticFairness(t *testing.T) {
	b := basic(t, routing.RoundRobin, 42)
	expected := []routing.ReplicaID{"a", "b", "c", "d", "a", "b", "c", "d", "a", "b", "c", "d", "a"}
	counts := map[routing.ReplicaID]int{}
	for _, want := range expected {
		got := draw(t, b)
		if got != want {
			t.Fatal(got, want)
		}
		counts[got]++
	}
	if !reflect.DeepEqual(counts, map[routing.ReplicaID]int{"a": 4, "b": 3, "c": 3, "d": 3}) {
		t.Fatal(counts)
	}
}
func TestRandomSeedReplayAndFixedDistribution(t *testing.T) {
	a, b := basic(t, routing.Random, 2024), basic(t, routing.Random, 2024)
	counts := map[routing.ReplicaID]int{}
	for i := 0; i < 10000; i++ {
		if i%17 == 0 {
			_ = a.Snapshot()
		}
		id := draw(t, a)
		if other := draw(t, b); id != other {
			t.Fatal("seed/Snapshot changed draw", i, id, other)
		}
		counts[id]++
	}
	// A fixed deterministic fixture, not a stochastic p-value test or research run.
	for _, id := range []routing.ReplicaID{"a", "b", "c", "d"} {
		if counts[id] < 2250 || counts[id] > 2750 {
			t.Fatal("fixed-seed distribution regression", counts)
		}
	}
}
func TestBasicPoliciesEmptySingletonAndMembershipChanges(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.RoundRobin, routing.Random, routing.LeastInflight, routing.P2CLIF, routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		t.Run(string(policy), func(t *testing.T) {
			b := basic(t, policy, 2024)
			for _, id := range []routing.ReplicaID{"b", "c", "d"} {
				if err := b.SetAvailable(id, false); err != nil {
					t.Fatal(err)
				}
			}
			for i := 0; i < 100; i++ {
				if id := draw(t, b); id != "a" {
					t.Fatal("DOWN selected", id)
				}
			}
			if err := b.SetAvailable("a", false); err != nil {
				t.Fatal(err)
			}
			if _, err := b.Pick(); !errors.Is(err, routing.ErrNoHealthy) {
				t.Fatal(err)
			}
			for _, id := range []routing.ReplicaID{"d", "b", "a"} {
				if err := b.SetAvailable(id, true); err != nil {
					t.Fatal(err)
				}
			}
			for i := 0; i < 100; i++ {
				if id := draw(t, b); id == "c" {
					t.Fatal("DOWN selected after recovery")
				}
			}
			if b.Snapshot().Inflight != 0 {
				t.Fatal("basic policy leaked reservation")
			}
		})
	}
}
