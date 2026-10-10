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
	if score := b.latencyScoreLocked(s, start); math.Abs(score-(140737.488355327+7e-9)) > 6e-11 {
		t.Fatal(score)
	}
	// Cold score tolerance is two float64 ulps at this large artificial value.
	// Underflow while occupied uses exactly the same cold rule.
	s.estimator.peak = .010
	score := b.latencyScoreLocked(s, start.Add(5000*time.Second))
	if math.Abs(score-(140737.488355327+7e-9)) > 6e-11 {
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

// Offline counterexample: a has one long pending request and three idle
// workers; b has two fresh pending requests and a higher learned base. The
// policy never receives worker counts. This checks the specified heuristic,
// not a measured performance advantage or disadvantage.
func TestDAELongJobFreeWorkersNegativeFixture(t *testing.T) {
	c := DefaultConfig(P2CDAE)
	c.DAE.Epsilon = 0
	clock := &countingClock{now: time.Unix(100, 0)}
	b, err := New(c, []Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b"}}, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	a, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.now = clock.now.Add(100 * time.Millisecond)
	if err = b.SetAvailable("a", false); err != nil {
		t.Fatal(err)
	}
	if err = b.SetAvailable("b", true); err != nil {
		t.Fatal(err)
	}
	b1, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	b2, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if err = b.SetAvailable("a", true); err != nil {
		t.Fatal(err)
	}
	b.byID["b"].estimator.fast = .012
	b.byID["b"].estimator.slow = .012
	if aScore, bScore := b.latencyScoreLocked(b.byID["a"], clock.now), b.latencyScoreLocked(b.byID["b"], clock.now); math.Abs(aScore-.100) > 1e-15 || math.Abs(bScore-.036) > 1e-15 {
		t.Fatal(aScore, bScore)
	}
	chosen, err := b.Pick()
	if err != nil || chosen.ReplicaID() != "b" {
		t.Fatal(chosen, err)
	}
	for _, lease := range []*Lease{a, b1, b2, chosen} {
		if _, err = b.Complete(lease, Outcome{Kind: NotSent}); err != nil {
			t.Fatal(err)
		}
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("not drained")
	}
}

func TestDAEAgeThresholdCapAndBetaZero(t *testing.T) {
	c := DefaultConfig(P2CDAE)
	c.DAE.Epsilon = 0
	clock := &countingClock{now: time.Unix(100, 0)}
	b, err := New(c, []Replica{{ID: "a", InitiallyAvailable: true}}, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	lease, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	s := b.byID["a"]
	for _, v := range []struct {
		age  time.Duration
		want float64
	}{{0, .020}, {20 * time.Millisecond, .020}, {21 * time.Millisecond, .021}, {100 * time.Millisecond, .100}, {3 * time.Second, 2.0}} {
		clock.now = lease.reservedAt.Add(v.age)
		got := b.latencyScoreLocked(s, clock.now)
		if math.Abs(got-v.want) > 1e-15 {
			t.Fatal(v, got)
		}
	}
	// Beta zero is structural: even arbitrarily old pending work contributes 0.
	b.config.DAE.Beta = 0
	if got := b.latencyScoreLocked(s, clock.now); got != .020 {
		t.Fatal(got)
	}
	if _, err = b.Complete(lease, Outcome{Kind: NotSent}); err != nil {
		t.Fatal(err)
	}
	if b.ageScoreLocked(s, clock.now, .5) != 0 {
		t.Fatal("empty list has age")
	}
}

func TestPeakWithAgePreservesColdPenalty(t *testing.T) {
	c, err := ConfigFor(P2CPeakEWMA, WithAge)
	if err != nil {
		t.Fatal(err)
	}
	c.Peak.Epsilon = 0
	clock := &countingClock{now: time.Unix(100, 0)}
	b, err := New(c, []Replica{{ID: "a", InitiallyAvailable: true}}, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	lease, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.now = clock.now.Add(100 * time.Millisecond)
	s := b.byID["a"]
	if got := b.latencyScoreLocked(s, clock.now); math.Abs(got-(140737.488355327+1e-9)) > 6e-11 {
		t.Fatal("age removed cold penalty", got)
	}
	// Warm base 10ms: one source Get plus max with age yields 100ms.
	s.estimator.peak = .010
	s.estimator.updatedAt = clock.now
	if got := b.latencyScoreLocked(s, clock.now); math.Abs(got-.100) > 1e-15 {
		t.Fatal(got)
	}
	if _, err = b.Complete(lease, Outcome{Kind: NotSent}); err != nil {
		t.Fatal(err)
	}
}
