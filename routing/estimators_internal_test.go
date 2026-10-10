package routing

import (
	"math"
	"testing"
	"time"
)

// Literal vectors derived from both Finagle sources at
// ca472deb355c7d3b8d7eb077223991e8c8f4ad8b. No network at test time.
func TestPeakPinnedScalarVectors(t *testing.T) {
	start := time.Unix(100, 0)
	e := estimatorState{updatedAt: start}
	checks := []struct {
		at           time.Duration
		sample, want float64
	}{
		{0, 0, 0},
		{10 * time.Millisecond, .010, .010},
		{5010 * time.Millisecond, 0, .0036787944117144233},
		{10010 * time.Millisecond, .002, .0026175939500232425},
		{10010 * time.Millisecond, .020, .020},
		{10010 * time.Millisecond, .002, .020},
		{10010 * time.Millisecond, 0, .020},
		{10010*time.Millisecond + 5000*time.Second, 0, 0},
	}
	for _, c := range checks {
		e.observePeak(c.sample, start.Add(c.at), 5*time.Second)
		if math.Abs(e.peak-c.want) > 1e-15 || !e.peakInitialized || !e.updatedAt.Equal(start.Add(c.at)) {
			t.Fatalf("at=%v: got%+.17g want%.17g state=%+v", c.at, e.peak, c.want, e)
		}
	}
	b, err := New(DefaultConfig(P2CPeakEWMA), []Replica{{ID: "a", InitiallyAvailable: true}}, Options{})
	if err != nil {
		t.Fatal(err)
	}
	s := b.replicas[0]
	b.resetEstimatorLocked(s, start)
	if score := b.latencyScoreLocked(s, start); score != 0 {
		t.Fatal(score)
	}
	s.inflight = 7
	if score := b.latencyScoreLocked(s, start); math.Abs(score-(140737.488355327+7e-9)) > 1e-11 {
		t.Fatal(score)
	}
	// Underflow while occupied uses exactly the same cold rule.
	s.estimator.peak = .010
	score := b.latencyScoreLocked(s, start.Add(5000*time.Second))
	if math.Abs(score-(140737.488355327+7e-9)) > 1e-11 {
		t.Fatal(score)
	}
}

type countingClock struct {
	now   time.Time
	calls int
}

func (c *countingClock) Now() time.Time { c.calls++; return c.now }

func TestPeakCandidateReadsShareCapturedClock(t *testing.T) {
	c := DefaultConfig(P2CPeakEWMA)
	c.Peak.Epsilon = 0
	clock := &countingClock{now: time.Unix(100, 0)}
	b, err := New(c, []Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}}, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	before := clock.calls
	lease, err := b.Pick()
	if err != nil || clock.calls != before+1 {
		t.Fatal(err, clock.calls, before)
	}
	for _, s := range b.replicas {
		if !s.estimator.peakInitialized || !s.estimator.updatedAt.Equal(clock.now) {
			t.Fatal("pair candidate was not read", s.estimator)
		}
	}
	if _, err = b.Complete(lease, Outcome{Kind: NotSent}); err != nil {
		t.Fatal(err)
	}
}
