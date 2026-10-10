package health

import (
	"context"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestCommonHealthRecoveryResetsEveryLatencyVariant(t *testing.T) {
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
			clock := &fakeClock{now: time.Unix(100, 0)}
			config, err := routing.ConfigFor(test.policy, test.variant)
			if err != nil {
				t.Fatal(err)
			}
			b, err := routing.New(config, []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{Clock: clock})
			if err != nil {
				t.Fatal(err)
			}
			m, err := New(DefaultConfig(), b, Options{Clock: clock})
			if err != nil {
				t.Fatal(err)
			}
			old, err := m.Pick()
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() {
				// If an assertion fails early, still release the retained test obligation.
				_, _ = m.Complete(old, routing.Outcome{Kind: routing.NotSent})
				ctx, cancel := context.WithTimeout(context.Background(), time.Second)
				defer cancel()
				if err := m.Close(ctx); err != nil {
					t.Error(err)
				}
			})
			for i := 0; i < 3; i++ {
				clock.advance(100 * time.Millisecond)
				finish(t, m, routing.UpstreamFailure)
			}
			if row(m).Available {
				t.Fatal("passive health failed to mark DOWN")
			}
			clock.advance(2 * time.Second)
			probe(t, m, true)
			probe(t, m, true)
			reset := m.Snapshot().Replicas[0]
			if !reset.Available || reset.Epoch != 2 || reset.Inflight != 1 || reset.OldestAge != 2300*time.Millisecond || !reset.EstimatorUpdatedAt.Equal(clock.Now()) {
				t.Fatal(reset)
			}
			switch test.policy {
			case routing.P2CEWMA:
				if reset.EWMASeconds != .010 {
					t.Fatal(reset)
				}
			case routing.P2CPeakEWMA:
				if reset.PeakSeconds != 0 || reset.PeakInitialized {
					t.Fatal(reset)
				}
			case routing.P2CDAE:
				if reset.FastSeconds != .010 || reset.SlowSeconds != .010 {
					t.Fatal(reset)
				}
			}
			clock.advance(100 * time.Millisecond)
			receipt, err := m.Complete(old, routing.Outcome{Attempted: true, Kind: routing.UpstreamFailure})
			if err != nil || receipt.Eligible {
				t.Fatal(receipt, err)
			}
			after := m.Snapshot().Replicas[0]
			if after.Inflight != 0 || after.OldestAge != 0 || after.EWMASeconds != reset.EWMASeconds || after.PeakSeconds != reset.PeakSeconds || after.PeakInitialized != reset.PeakInitialized || after.FastSeconds != reset.FastSeconds || after.SlowSeconds != reset.SlowSeconds || !after.EstimatorUpdatedAt.Equal(reset.EstimatorUpdatedAt) || row(m).PassiveFailures != 0 {
				t.Fatal("late feedback contaminated recovery", after, row(m))
			}
		})
	}
}
