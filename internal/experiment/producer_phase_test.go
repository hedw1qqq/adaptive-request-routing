package experiment

import (
	"context"
	"errors"
	"net/http"
	"sync/atomic"
	"testing"
	"time"
)

func phaseController(t *testing.T, options ControlOptions, calls *atomic.Int64) *Controller {
	t.Helper()
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) { calls.Add(1); echoAdmin(w, r) })
	options.Timeout = time.Second
	c, err := NewController("synthetic_test_fixture", targets, options)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(c.Close)
	return c
}

func TestProducerPhaseBindingBeforeFutureBarrier(t *testing.T) {
	clock, source, launch := clockFixture(t)
	var calls atomic.Int64
	var persisted atomic.Int64
	c := phaseController(t, ControlOptions{RecordBinding: func(b ProducerBinding) error {
		persisted.Add(1)
		b.Producer.ClockProbes[0].SentUnixMS = 42
		b.HostProbes[0].ReceivedOffsetNS = 42
		return nil
	}}, &calls)
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: .01, EventID: "after-boundary", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	waiting, release := make(chan time.Time, 2), make(chan struct{})
	c.waitUntil = func(ctx context.Context, deadline time.Time) error {
		waiting <- deadline
		select {
		case <-release:
			c.now = func() time.Time { return deadline.Add(time.Millisecond) }
			return nil
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	type result struct {
		b    ProducerBinding
		rows []TimelineEvent
		err  error
	}
	done := make(chan result, 1)
	go func() {
		b, rows, err := c.RunProducerEvents(ctx, clock, source, time.Now(), 2*time.Second)
		done <- result{b, rows, err}
	}()
	for _, want := range []time.Duration{2*time.Second + 9500*time.Microsecond, 2*time.Second + 19500*time.Microsecond} {
		select {
		case deadline := <-waiting:
			if deadline.Sub(launch) != want || calls.Load() != 4 || persisted.Load() != 1 {
				t.Fatal("wrong phase order", deadline.Sub(launch), calls.Load(), persisted.Load())
			}
		case <-ctx.Done():
			t.Fatal("missing monotonic barrier", ctx.Err())
		}
		release <- struct{}{}
	}
	select {
	case got := <-done:
		if got.err != nil || len(got.rows) != 1 || calls.Load() != 5 {
			t.Fatal(got.err, got.rows, calls.Load())
		}
		row := got.rows[0]
		if row.Outcome != "applied" || row.AnchorUncertaintyNS != nil || *row.ActualLowerOffsetNS != int64(11*time.Millisecond) {
			t.Fatal(row)
		}
		if got.b.H1Eligible || got.b.H2Eligible || got.b.ClockErrorBoundNS != nil || got.b.Producer.ClockProbes[0].SentUnixMS != 1000 || got.b.HostProbes[0].ReceivedOffsetNS != 0 {
			t.Fatal("binding mutated/certified", got.b)
		}
		assertTimeline(t, row)
		if _, _, err := c.RunProducerEvents(ctx, clock, source, time.Now(), 2*time.Second); err == nil {
			t.Fatal("event batch replayed")
		}
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
}

func TestProducerPhaseCanceledOrClosedWarmupReturnsUnattemptedEvents(t *testing.T) {
	for _, closed := range []bool{false, true} {
		t.Run(map[bool]string{false: "cancel", true: "close"}[closed], func(t *testing.T) {
			clock, source, _ := clockFixture(t)
			var calls atomic.Int64
			c := phaseController(t, ControlOptions{}, &calls)
			cfg := controlConfig(t)
			cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "pending", Type: "state", ReplicaIDs: []string{"replica-1", "replica-2"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
			if _, err := c.Initialize(context.Background(), cfg); err != nil {
				t.Fatal(err)
			}
			waiting := make(chan struct{})
			c.waitUntil = func(ctx context.Context, _ time.Time) error { close(waiting); <-ctx.Done(); return ctx.Err() }
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			done := make(chan error, 1)
			go func() {
				b, rows, err := c.RunProducerEvents(ctx, clock, source, time.Now(), 2*time.Second)
				if len(rows) != 2 || b.Kind != "producer_clock_binding" || !errors.Is(err, context.Canceled) {
					t.Error("missing canceled phase", b, rows, err)
				}
				for _, row := range rows {
					assertTimeline(t, row)
					if row.Attempted || row.SentUTC != nil || row.AckUTC != nil || row.ActualLowerOffsetNS != nil {
						t.Error("canceled barrier dispatched", row)
					}
				}
				done <- err
			}()
			select {
			case <-waiting:
			case <-time.After(3 * time.Second):
				t.Fatal("barrier not reached")
			}
			if closed {
				c.Close()
			} else {
				cancel()
			}
			select {
			case <-done:
			case <-time.After(3 * time.Second):
				t.Fatal("canceled barrier leaked")
			}
			if calls.Load() != 4 {
				t.Fatal("canceled warmup sent faults", calls.Load())
			}
		})
	}
}

func TestProducerPhaseIdentityReadinessAndInvalidSource(t *testing.T) {
	clock, source, _ := clockFixture(t)
	var calls atomic.Int64
	c := phaseController(t, ControlOptions{}, &calls)
	if _, _, err := c.RunProducerEvents(context.Background(), clock, source, time.Now(), 0); err == nil || clock.bound {
		t.Fatal("bound before initial ACK", err)
	}
	if _, err := c.Initialize(context.Background(), controlConfig(t)); err != nil {
		t.Fatal(err)
	}
	if _, _, err := c.RunProducerEvents(context.Background(), nil, source, time.Now(), 0); err == nil {
		t.Fatal("nil clock accepted")
	}
	foreign, _ := NewProducerClock("foreign", time.Now())
	if _, _, err := c.RunProducerEvents(context.Background(), foreign, source, time.Now(), 0); err == nil || foreign.bound {
		t.Fatal("foreign clock accepted", err)
	}
	bad := source
	bad.ClockProbes = nil
	if _, _, err := c.RunProducerEvents(context.Background(), clock, bad, time.Now(), 0); !errors.Is(err, ErrProducerClock) {
		t.Fatal(err)
	}
	if _, _, err := c.RunProducerEvents(context.Background(), clock, source, time.Now(), 0); err == nil {
		t.Fatal("invalid source run retried")
	}
	if calls.Load() != 4 {
		t.Fatal("invalid source sent fault", calls.Load())
	}
}

func TestProducerPhaseBindingRecorderFailureCancelsDispatch(t *testing.T) {
	clock, source, _ := clockFixture(t)
	var calls atomic.Int64
	writeError := errors.New("synthetic binding persistence failure")
	c := phaseController(t, ControlOptions{RecordBinding: func(ProducerBinding) error { return writeError }}, &calls)
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "blocked", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	b, rows, err := c.RunProducerEvents(context.Background(), clock, source, time.Now(), time.Second)
	if !errors.Is(err, writeError) || len(rows) != 1 || rows[0].Attempted || b.Kind != "producer_clock_binding" || calls.Load() != 4 {
		t.Fatal(b, rows, err, calls.Load())
	}
	assertTimeline(t, rows[0])
}

func TestProducerPhaseEmptyTimelineStillWaitsWarmup(t *testing.T) {
	clock, source, _ := clockFixture(t)
	var calls atomic.Int64
	c := phaseController(t, ControlOptions{}, &calls)
	if _, err := c.Initialize(context.Background(), controlConfig(t)); err != nil {
		t.Fatal(err)
	}
	barrierError := errors.New("synthetic warmup barrier failure")
	c.waitUntil = func(context.Context, time.Time) error { return barrierError }
	_, rows, err := c.RunProducerEvents(context.Background(), clock, source, time.Now(), 2*time.Second)
	if !errors.Is(err, barrierError) || len(rows) != 0 {
		t.Fatal("empty timeline bypassed barrier", rows, err)
	}
}
