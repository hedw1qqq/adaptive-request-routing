package consumer_test

import (
	"context"
	"errors"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"testing"
)

func TestPublicConfig(t *testing.T) {
	config := routing.DefaultConfig(routing.RoundRobin)
	if err := config.Validate(); err != nil {
		t.Fatal(err)
	}
}

func TestExternalLifecycle(t *testing.T) {
	b, err := routing.New(routing.DefaultConfig(routing.RoundRobin),
		[]routing.Replica{{ID: "service-a", InitiallyAvailable: true}}, routing.Options{RoutingSeed: 7})
	if err != nil {
		t.Fatal(err)
	}
	lease, err := b.Pick()
	if err != nil || lease.ReplicaID() != "service-a" {
		t.Fatal(lease, err)
	}
	if _, err := b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success}); err != nil {
		t.Fatal(err)
	}
	if _, err := b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrAlreadyCompleted) {
		t.Fatal(err)
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("lease leaked")
	}
	if err := b.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if _, err := b.Pick(); !errors.Is(err, routing.ErrClosed) {
		t.Fatal(err)
	}
}

func TestExternalLatencyPolicies(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA} {
		b, err := routing.New(routing.DefaultConfig(policy), []routing.Replica{{ID: "service-a", InitiallyAvailable: true}}, routing.Options{RoutingSeed: 7})
		if err != nil {
			t.Fatal(err)
		}
		lease, err := b.Pick()
		if err != nil {
			t.Fatal(err)
		}
		if _, err = b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success}); err != nil {
			t.Fatal(err)
		}
		if b.Snapshot().Inflight != 0 {
			t.Fatal("reservation leaked")
		}
		if err = b.Close(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
}
