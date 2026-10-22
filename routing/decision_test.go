package routing_test

import (
	"reflect"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestDecisionReceiptIsImmutableAndOwnsCandidates(t *testing.T) {
	c := routing.DefaultConfig(routing.P2CPeakEWMA)
	c.Peak.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}})
	lease := mustPick(t, b)
	d := lease.Decision()
	if d.Sequence != 0 || d.ReplicaID != lease.ReplicaID() || d.InflightBefore != 0 || d.CandidateCount != 2 || !d.ScoreKnown || d.ScoreSeconds != 0 || d.Reason != routing.PolicySelection || !d.At.Equal(clock.Now()) {
		t.Fatal(d)
	}
	original := d
	d.Candidates[0].Inflight = 999
	if !reflect.DeepEqual(original, lease.Decision()) {
		t.Fatal("receipt aliases candidates")
	}
	clock.add(10 * time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	if !reflect.DeepEqual(original, lease.Decision()) {
		t.Fatal("completion rewrote receipt")
	}
	next := mustPick(t, b)
	if next.Decision().Sequence != 1 {
		t.Fatal("nonunique sequence")
	}
	mustComplete(t, b, next, routing.NotSent)
}

func TestDAEDecisionCounterfactualUsesSamePair(t *testing.T) {
	for _, variant := range []routing.Variant{routing.Default, routing.NoAge, routing.Single} {
		c, err := routing.ConfigFor(routing.P2CDAE, variant)
		if err != nil {
			t.Fatal(err)
		}
		c.DAE.Epsilon = 0
		b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a"}, {ID: "b", InitiallyAvailable: true}})
		clock.add(20 * time.Second)
		learned := mustPick(t, b)
		clock.add(40 * time.Millisecond)
		mustComplete(t, b, learned, routing.Success)
		if err := b.SetAvailable("a", true); err != nil {
			t.Fatal(err)
		}
		pending := mustPick(t, b)
		clock.add(100 * time.Millisecond)
		selected := mustPick(t, b)
		d := selected.Decision()
		if !d.AgeActive || !d.AgeChangesWinner || d.CandidateCount != 2 || d.HypotheticalWinner == d.ReplicaID {
			t.Fatal(d)
		}
		for _, candidate := range d.Candidates {
			if candidate.ReplicaID == "a" && (candidate.Inflight != 1 || candidate.OldestAge != 100*time.Millisecond) {
				t.Fatal(candidate)
			}
		}
		mustComplete(t, b, selected, routing.NotSent)
		mustComplete(t, b, pending, routing.NotSent)
	}
}

func TestDAESingleHealthyReplicaHasNoAgeCounterfactual(t *testing.T) {
	c, err := routing.ConfigFor(routing.P2CDAE, routing.Single)
	if err != nil {
		t.Fatal(err)
	}
	c.DAE.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	pending := mustPick(t, b)
	clock.add(100 * time.Millisecond)
	selected := mustPick(t, b)
	d := selected.Decision()
	if d.CandidateCount != 0 || d.AgeActive || d.AgeChangesWinner {
		t.Fatal("one healthy replica is not a same-pair observation", d)
	}
	mustComplete(t, b, selected, routing.NotSent)
	mustComplete(t, b, pending, routing.NotSent)
}

func TestDecisionReadsDoNotChangePolicyTrajectory(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		c := routing.DefaultConfig(policy)
		replicas := []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}, {ID: "c", InitiallyAvailable: true}}
		a, ac := newLatencyPolicy(t, c, replicas)
		b, bc := newLatencyPolicy(t, c, replicas)
		for i := 0; i < 200; i++ {
			al, bl := mustPick(t, a), mustPick(t, b)
			if al.ReplicaID() != bl.ReplicaID() {
				t.Fatal("observer changed selection")
			}
			d := al.Decision()
			for j := 0; j < 10; j++ {
				if !reflect.DeepEqual(d, al.Decision()) {
					t.Fatal("read changed receipt")
				}
			}
			ac.add(3 * time.Millisecond)
			bc.add(3 * time.Millisecond)
			mustComplete(t, a, al, routing.Success)
			mustComplete(t, b, bl, routing.Success)
			if !reflect.DeepEqual(a.Snapshot(), b.Snapshot()) {
				t.Fatal("observer changed estimator/RNG")
			}
		}
	}
}

func TestDecisionReadConcurrentWithCompletion(t *testing.T) {
	b, clock := newLatencyPolicy(t, routing.DefaultConfig(routing.P2CPeakEWMA), []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	lease := mustPick(t, b)
	original := lease.Decision()
	var wg sync.WaitGroup
	for worker := 0; worker < 8; worker++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := 0; i < 100; i++ {
				if !reflect.DeepEqual(original, lease.Decision()) {
					t.Error("receipt mutated")
				}
			}
		}()
	}
	clock.add(time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	wg.Wait()
}
