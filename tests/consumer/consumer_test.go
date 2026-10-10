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

func TestExternalRegisteredVariants(t *testing.T) {
	cases := []struct {
		policy  routing.PolicyID
		variant routing.Variant
	}{
		{routing.P2CDAE, routing.Default}, {routing.P2CDAE, routing.NoAge}, {routing.P2CDAE, routing.Single}, {routing.P2CDAE, routing.NoExplore},
		{routing.P2CPeakEWMA, routing.WithAge}, {routing.P2CPeakEWMA, routing.NoExplore},
	}
	for _, test := range cases {
		config, err := routing.ConfigFor(test.policy, test.variant)
		if err != nil {
			t.Fatal(err)
		}
		b, err := routing.New(config, []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{})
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
		if err = b.Close(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
}

func TestExternalImmutableDecision(t *testing.T) {
	b, err := routing.New(routing.DefaultConfig(routing.P2CDAE), []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}}, routing.Options{})
	if err != nil {
		t.Fatal(err)
	}
	lease, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	d := lease.Decision()
	if d.ReplicaID != lease.ReplicaID() || d.InflightBefore != 0 || d.WaitDuration < 0 || d.ComputeDuration < 0 {
		t.Fatal(d)
	}
	if _, err = b.Complete(lease, routing.Outcome{Kind: routing.NotSent}); err != nil {
		t.Fatal(err)
	}
	if lease.Decision() != d {
		t.Fatal("receipt not immutable")
	}
	if err = b.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}
