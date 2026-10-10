package routing_test

import (
	"context"
	"errors"
	"reflect"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestDAEAgeChangesChoiceBeforeSlowCompletion(t *testing.T) {
	for _, variant := range []routing.Variant{routing.Default, routing.NoAge} {
		c, err := routing.ConfigFor(routing.P2CDAE, variant)
		if err != nil {
			t.Fatal(err)
		}
		c.DAE.Epsilon = 0
		b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a"}, {ID: "b", InitiallyAvailable: true}})
		// Warm b from actual eligible feedback. No speed/queue oracle reaches policy.
		clock.add(20 * time.Second)
		learned := mustPick(t, b)
		clock.add(40 * time.Millisecond)
		mustComplete(t, b, learned, routing.Success)
		if err := b.SetAvailable("a", true); err != nil {
			t.Fatal(err)
		}
		pending := mustPick(t, b)
		if pending.ReplicaID() != "a" {
			t.Fatal("expected fast prior host")
		}
		clock.add(100 * time.Millisecond)
		chosen := mustPick(t, b)
		want := routing.ReplicaID("b")
		if variant == routing.NoAge {
			want = "a"
		}
		if chosen.ReplicaID() != want {
			t.Fatal(variant, chosen.ReplicaID(), want, b.Snapshot())
		}
		mustComplete(t, b, chosen, routing.NotSent)
		mustComplete(t, b, pending, routing.NotSent)
		if b.Snapshot().Replicas[0].OldestAge != 0 {
			t.Fatal("age remained after drain")
		}
	}
}

func TestDAECompletionOrderNegativeFixture(t *testing.T) {
	for _, slowFirst := range []bool{true, false} {
		c := routing.DefaultConfig(routing.P2CDAE)
		c.DAE.Epsilon = 0
		b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
		clock.add(400 * time.Millisecond)
		slow := mustPick(t, b)
		clock.add(90 * time.Millisecond)
		fast := mustPick(t, b)
		clock.add(10 * time.Millisecond)
		if slowFirst {
			mustComplete(t, b, slow, routing.Success)
			mustComplete(t, b, fast, routing.Success)
		} else {
			mustComplete(t, b, fast, routing.Success)
			mustComplete(t, b, slow, routing.Success)
		}
		s := b.Snapshot().Replicas[0]
		if slowFirst {
			near(t, s.FastSeconds, .0668908502945702)
			near(t, s.SlowSeconds, .018564632376763646)
		} else {
			near(t, s.FastSeconds, .010)
			near(t, s.SlowSeconds, .010)
		}
	}
}

func TestDAESingleAndReadOnlyStaleRecovery(t *testing.T) {
	c, err := routing.ConfigFor(routing.P2CDAE, routing.Single)
	if err != nil {
		t.Fatal(err)
	}
	c.DAE.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	lease := mustPick(t, b)
	clock.add(500 * time.Millisecond)
	mustComplete(t, b, lease, routing.UpstreamFailure)
	s := b.Snapshot().Replicas[0]
	near(t, s.FastSeconds, 1.2679199120688296)
	if s.FastSeconds != s.SlowSeconds {
		t.Fatal("equal tau diverged")
	}
	clock.add(5 * time.Second)
	lease = mustPick(t, b)
	after := b.Snapshot().Replicas[0]
	if after.FastSeconds != s.FastSeconds || after.SlowSeconds != s.SlowSeconds || !after.EstimatorUpdatedAt.Equal(s.EstimatorUpdatedAt) {
		t.Fatal("DAE decayed on read")
	}
	clock.add(10 * time.Millisecond)
	mustComplete(t, b, lease, routing.Success)
	recovered := b.Snapshot().Replicas[0]
	if recovered.FastSeconds >= s.FastSeconds || recovered.FastSeconds != recovered.SlowSeconds {
		t.Fatal("fresh sample did not recover", recovered)
	}
}

func TestDAEEpochResetRetainsOldPending(t *testing.T) {
	c := routing.DefaultConfig(routing.P2CDAE)
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	learned := mustPick(t, b)
	clock.add(time.Second)
	mustComplete(t, b, learned, routing.UpstreamFailure)
	old := mustPick(t, b)
	clock.add(100 * time.Millisecond)
	if err := b.SetAvailable("a", false); err != nil {
		t.Fatal(err)
	}
	if err := b.SetAvailable("a", true); err != nil {
		t.Fatal(err)
	}
	reset := b.Snapshot().Replicas[0]
	if reset.Inflight != 1 || reset.OldestAge != 100*time.Millisecond || reset.Epoch != 2 {
		t.Fatal(reset)
	}
	near(t, reset.FastSeconds, .010)
	near(t, reset.SlowSeconds, .010)
	clock.add(time.Second)
	if mustComplete(t, b, old, routing.Success).Eligible {
		t.Fatal("old epoch learned")
	}
	after := b.Snapshot().Replicas[0]
	if after.FastSeconds != reset.FastSeconds || after.SlowSeconds != reset.SlowSeconds || !after.EstimatorUpdatedAt.Equal(reset.EstimatorUpdatedAt) {
		t.Fatal(after)
	}
}

func TestDAEMatchedConfigurationDiffWhitelist(t *testing.T) {
	base := routing.DefaultConfig(routing.P2CDAE)
	noage, err := routing.ConfigFor(routing.P2CDAE, routing.NoAge)
	if err != nil {
		t.Fatal(err)
	}
	if noage.DAE.Beta != 0 || base.DAE.Beta != .5 {
		t.Fatal("wrong beta")
	}
	noage.Variant = base.Variant
	noage.DAE.Beta = base.DAE.Beta
	if !reflect.DeepEqual(base, noage) {
		t.Fatal("matched pair differs beyond beta/label")
	}
}

func TestPeakWithAgeVariantRetainsScalarSemantics(t *testing.T) {
	c, err := routing.ConfigFor(routing.P2CPeakEWMA, routing.WithAge)
	if err != nil {
		t.Fatal(err)
	}
	c.Peak.Epsilon = 0
	b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
	pending := mustPick(t, b)
	clock.add(10 * time.Millisecond)
	completed := mustPick(t, b)
	clock.add(10 * time.Millisecond)
	mustComplete(t, b, completed, routing.Success)
	clock.add(100 * time.Millisecond)
	other := mustPick(t, b)
	s := b.Snapshot().Replicas[0]
	// Warm cost still follows scalar Get, while score adds the age max.
	near(t, s.PeakSeconds, .009801986733067553)
	mustComplete(t, b, pending, routing.NotSent)
	mustComplete(t, b, other, routing.NotSent)
}

func TestRegisteredLatencyVariantsLifecycle(t *testing.T) {
	cases := []struct {
		policy  routing.PolicyID
		variant routing.Variant
	}{
		{routing.P2CEWMA, routing.Default},
		{routing.P2CPeakEWMA, routing.Default}, {routing.P2CPeakEWMA, routing.NoExplore}, {routing.P2CPeakEWMA, routing.WithAge},
		{routing.P2CDAE, routing.Default}, {routing.P2CDAE, routing.NoAge}, {routing.P2CDAE, routing.Single}, {routing.P2CDAE, routing.NoExplore},
	}
	for _, test := range cases {
		t.Run(string(test.policy)+"/"+string(test.variant), func(t *testing.T) {
			c, err := routing.ConfigFor(test.policy, test.variant)
			if err != nil {
				t.Fatal(err)
			}
			b, clock := newLatencyPolicy(t, c, []routing.Replica{{ID: "a", InitiallyAvailable: true}})
			lease := mustPick(t, b)
			clock.add(20 * time.Millisecond)
			if !mustComplete(t, b, lease, routing.Success).Eligible {
				t.Fatal("eligible sample lost")
			}
			if _, err = b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success}); !errors.Is(err, routing.ErrAlreadyCompleted) {
				t.Fatal(err)
			}
			if err = b.SetAvailable("a", false); err != nil {
				t.Fatal(err)
			}
			if _, err = b.Pick(); !errors.Is(err, routing.ErrNoHealthy) {
				t.Fatal(err)
			}
			if err = b.Close(context.Background()); err != nil {
				t.Fatal(err)
			}
		})
	}
}
