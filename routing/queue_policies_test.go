package routing_test

import (
	"context"
	"sync"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func queuedState(t *testing.T, policy routing.PolicyID, weights []int) *routing.Balancer {
	t.Helper()
	ids := []routing.ReplicaID{"a", "b", "c", "d"}
	replicas := make([]routing.Replica, len(weights))
	for i := range weights {
		replicas[i].ID = ids[i]
	}
	b, err := routing.New(routing.DefaultConfig(policy), replicas, routing.Options{RoutingSeed: 42, Clock: &fakeClock{}})
	if err != nil {
		t.Fatal(err)
	}
	var held []*routing.Lease
	for i, n := range weights {
		if err := b.SetAvailable(ids[i], true); err != nil {
			t.Fatal(err)
		}
		for j := 0; j < n; j++ {
			l, err := b.Pick()
			if err != nil {
				t.Fatal(err)
			}
			held = append(held, l)
		}
		if err := b.SetAvailable(ids[i], false); err != nil {
			t.Fatal(err)
		}
	}
	for i := range weights {
		if err := b.SetAvailable(ids[i], true); err != nil {
			t.Fatal(err)
		}
	}
	t.Cleanup(func() {
		for _, l := range held {
			if _, err := b.Complete(l, routing.Outcome{Kind: routing.NotSent}); err != nil {
				t.Error(err)
			}
		}
		if err := b.Close(context.Background()); err != nil {
			t.Error(err)
		}
	})
	return b
}
func TestLeastInflightGlobalMinimumAndUniformTies(t *testing.T) {
	b := queuedState(t, routing.LeastInflight, []int{2, 6, 2, 3})
	counts := map[routing.ReplicaID]int{}
	for i := 0; i < 1000; i++ {
		id := draw(t, b)
		if id != "a" && id != "c" {
			t.Fatal("non-minimum chosen", id)
		}
		counts[id]++
	}
	if counts["a"] < 400 || counts["a"] > 600 {
		t.Fatal("fixed-seed tie regression", counts)
	}
}
func TestP2CInflightWithTwoReplicasAlwaysComparesBoth(t *testing.T) {
	b := queuedState(t, routing.P2CLIF, []int{1, 4})
	for i := 0; i < 1000; i++ {
		if id := draw(t, b); id != "a" {
			t.Fatal("pair did not compare both replicas", id)
		}
	}
}
func TestQueuePoliciesAtomicPickAndReservation(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.LeastInflight, routing.P2CLIF} {
		t.Run(string(policy), func(t *testing.T) {
			b := queuedState(t, policy, []int{0, 0})
			leases := make(chan *routing.Lease, 200)
			var wg sync.WaitGroup
			for i := 0; i < 200; i++ {
				wg.Add(1)
				go func() {
					defer wg.Done()
					l, err := b.Pick()
					if err != nil {
						t.Error(err)
						return
					}
					leases <- l
				}()
			}
			wg.Wait()
			close(leases)
			s := b.Snapshot()
			if s.Inflight != 200 || s.Replicas[0].Inflight != 100 || s.Replicas[1].Inflight != 100 {
				t.Fatal("selection and reservation were not atomic", s)
			}
			for l := range leases {
				if _, err := b.Complete(l, routing.Outcome{Kind: routing.NotSent}); err != nil {
					t.Fatal(err)
				}
			}
		})
	}
}
