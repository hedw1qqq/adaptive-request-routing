package replica

import (
	"context"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

func awaitTimingSignal(t *testing.T, signal <-chan struct{}, unlock func()) {
	t.Helper()
	select {
	case <-signal:
	case <-time.After(2 * time.Second):
		if unlock != nil {
			unlock()
		}
		t.Fatal("timing boundary not reached")
	}
}

func closeTimingPool(t *testing.T, p *Pool) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	if err := p.Close(ctx); err != nil {
		t.Error(err)
	}
}

func TestServiceDurationExcludesCompletionLockContention(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	started, releaseExecution, finishCaptured := make(chan struct{}), make(chan struct{}), make(chan struct{})
	events := make(chan Event, 1)
	p, err := New(config(), Options{Execute: func(ctx context.Context, r contracts.WorkRequest, multiplier float64) (string, error) {
		close(started)
		select {
		case <-releaseExecution:
			return "ok", nil
		case <-ctx.Done():
			return "", ctx.Err()
		}
	}, OnTerminal: func(event Event) { events <- event }})
	if err != nil {
		cancel()
		t.Fatal(err)
	}
	defer closeTimingPool(t, p)
	defer cancel()
	var calls atomic.Int64
	p.now = func() time.Time {
		call := calls.Add(1)
		stamp := p.started.Add(time.Duration(call) * time.Millisecond)
		// Entry, admission, start, then completion. Signal only after the
		// actual end timestamp has been captured, independently of scheduling.
		if call == 4 {
			close(finishCaptured)
		}
		return stamp
	}
	done := make(chan Result, 1)
	go func() { result, _ := p.Do(ctx, request(0)); done <- result }()
	awaitTimingSignal(t, started, nil)
	p.mu.Lock()
	close(releaseExecution)
	awaitTimingSignal(t, finishCaptured, p.mu.Unlock)
	p.mu.Unlock()
	select {
	case result := <-done:
		if !result.EndAt.Equal(p.started.Add(4 * time.Millisecond)) {
			t.Fatalf("unexpected service end timestamp: %v", result.EndAt)
		}
		select {
		case event := <-events:
			want := int64(result.EndAt.Sub(result.StartAt))
			if event.ServiceDurationNS == nil || *event.ServiceDurationNS != want || event.EndOffsetNS != int64(result.EndAt.Sub(p.started)) {
				t.Fatalf("raw service duration/end do not match physical work: %+v", event)
			}
		case <-time.After(2 * time.Second):
			t.Fatal("raw event not emitted")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("job did not finish")
	}
}

func TestAdmissionTimestampExcludesEntryLockContention(t *testing.T) {
	p, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer closeTimingPool(t, p)
	entered := make(chan struct{})
	var calls atomic.Int64
	p.now = func() time.Time {
		call := calls.Add(1)
		stamp := p.started.Add(time.Duration(call) * time.Millisecond)
		if call == 1 {
			close(entered)
		}
		return stamp
	}
	p.mu.Lock()
	done := make(chan Result, 1)
	go func() { result, _ := p.Do(context.Background(), request(0)); done <- result }()
	awaitTimingSignal(t, entered, p.mu.Unlock)
	p.mu.Unlock()
	select {
	case result := <-done:
		if !result.AdmitAt.Equal(p.started.Add(2 * time.Millisecond)) {
			t.Fatalf("admission must use in-lock timestamp, got %v", result.AdmitAt)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("job did not finish")
	}
}
