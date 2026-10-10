package replica

import (
	"context"
	"errors"
	"strconv"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

func request(index uint64) contracts.WorkRequest {
	return contracts.WorkRequest{SchemaVersion: 1, RunID: "r", RequestID: "r:" + string(rune('a'+index)), WorkIndex: index, WorkClass: "short"}
}
func config() Config {
	return Config{ID: "replica-a", RunID: "r", Workers: 1, QueueCapacity: 2, FaultSeed: 7, Workload: Workload{Profile: "delay", Distribution: "deterministic", Mean: 10 * time.Millisecond, Short: 10 * time.Millisecond, Long: 10 * time.Millisecond, ResponseBytes: 256}}
}
func awaitStart(t *testing.T, starts <-chan uint64, index uint64) {
	t.Helper()
	select {
	case got := <-starts:
		if got != index {
			t.Fatalf("FIFO: got%d expected%d", got, index)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("worker did not start")
	}
}
func waitQueue(t *testing.T, p *Pool, count int) {
	t.Helper()
	deadline := time.NewTimer(2 * time.Second)
	defer deadline.Stop()
	for {
		if p.Snapshot().Queued == count {
			return
		}
		select {
		case <-deadline.C:
			t.Fatal("queue not reached")
		case <-time.After(time.Millisecond):
		}
	}
}

func TestBoundedFIFOOverflowAndQueuedCancellation(t *testing.T) {
	starts := make(chan uint64, 4)
	release := make(chan struct{})
	events := make(chan Event, 8)
	p, err := New(config(), Options{Execute: func(ctx context.Context, r contracts.WorkRequest, m float64) (string, error) {
		starts <- r.WorkIndex
		select {
		case <-release:
			return "ok", nil
		case <-ctx.Done():
			return "", ctx.Err()
		}
	}, OnTerminal: func(event Event) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	do := func(ctx context.Context, index uint64) {
		wg.Add(1)
		go func() { defer wg.Done(); _, _ = p.Do(ctx, request(index)) }()
	}
	do(context.Background(), 0)
	awaitStart(t, starts, 0)
	ctx, cancel := context.WithCancel(context.Background())
	do(ctx, 1)
	waitQueue(t, p, 1)
	do(context.Background(), 2)
	waitQueue(t, p, 2)
	if _, err := p.Do(context.Background(), request(4)); !errors.Is(err, ErrQueueFull) {
		t.Fatal(err)
	}
	cancel()
	waitQueue(t, p, 1)
	do(context.Background(), 3)
	waitQueue(t, p, 2)
	close(release)
	awaitStart(t, starts, 2)
	awaitStart(t, starts, 3)
	wg.Wait()
	if err := p.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	s := p.Snapshot()
	if s.Assigned != 0 || s.Executing != 0 || s.Queued != 0 {
		t.Fatal(s)
	}
	seen := map[string]bool{}
	for i := 0; i < 5; i++ {
		event := <-events
		if seen[event.RequestID] {
			t.Fatal("duplicate terminal event")
		}
		seen[event.RequestID] = true
		if event.EndOffsetNS < event.AdmitOffsetNS {
			t.Fatal(event)
		}
		if event.Outcome != "success" && event.StartOffsetNS != nil {
			t.Fatal("canceled queued/rejected work started")
		}
	}
	if _, err := p.Do(context.Background(), request(4)); !errors.Is(err, ErrUnavailable) {
		t.Fatal(err)
	}
}

func TestStateCapturedAtServiceStartAndIdempotency(t *testing.T) {
	started := make(chan float64, 2)
	release := make(chan struct{})
	p, err := New(config(), Options{Execute: func(ctx context.Context, r contracts.WorkRequest, m float64) (string, error) {
		started <- m
		if r.WorkIndex == 0 {
			<-release
		}
		return "ok", nil
	}})
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan Result, 2)
	go func() { result, _ := p.Do(context.Background(), request(0)); done <- result }()
	if m := <-started; m != 1 {
		t.Fatal(m)
	}
	go func() { result, _ := p.Do(context.Background(), request(1)); done <- result }()
	waitQueue(t, p, 1)
	state := contracts.AdminState{RunID: "r", EventID: "e1", ServiceMultiplier: 5, Available: true}
	ack, err := p.Apply(state)
	if err != nil {
		t.Fatal(err)
	}
	again, err := p.Apply(state)
	if err != nil || again != ack {
		t.Fatal(again, ack, err)
	}
	state.ServiceMultiplier = 6
	if _, err := p.Apply(state); !errors.Is(err, ErrConflict) {
		t.Fatal(err)
	}
	close(release)
	if m := <-started; m != 5 {
		t.Fatal("queued job captured too early", m)
	}
	a, b := <-done, <-done
	if a.Multiplier == 5 {
		a, b = b, a
	}
	if a.Multiplier != 1 || b.Multiplier != 5 {
		t.Fatal(a, b)
	}
	if b.StartAt.Before(b.AdmitAt) || b.EndAt.Before(b.StartAt) {
		t.Fatal("invalid timeline")
	}
	if err := p.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestRunningCancellationAndZeroQueue(t *testing.T) {
	c := config()
	c.QueueCapacity = 0
	starts := make(chan uint64, 1)
	p, err := New(c, Options{Execute: func(ctx context.Context, r contracts.WorkRequest, m float64) (string, error) {
		starts <- r.WorkIndex
		<-ctx.Done()
		return "", ctx.Err()
	}})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { _, err := p.Do(ctx, request(0)); done <- err }()
	awaitStart(t, starts, 0)
	if _, err := p.Do(context.Background(), request(1)); !errors.Is(err, ErrQueueFull) {
		t.Fatal(err)
	}
	cancel()
	if err := <-done; !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	closeCtx, closeCancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer closeCancel()
	if err := p.Close(closeCtx); err != nil {
		t.Fatal(err)
	}
}

func TestMultipleWorkerCapacityAndBoundedAdminHistory(t *testing.T) {
	c := config()
	c.Workers = 3
	c.QueueCapacity = 1
	starts := make(chan uint64, 3)
	release := make(chan struct{})
	p, err := New(c, Options{Execute: func(ctx context.Context, r contracts.WorkRequest, m float64) (string, error) {
		starts <- r.WorkIndex
		<-release
		return "ok", nil
	}})
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	for i := uint64(0); i < 3; i++ {
		wg.Add(1)
		go func(index uint64) { defer wg.Done(); _, _ = p.Do(context.Background(), request(index)) }(i)
	}
	for i := 0; i < 3; i++ {
		select {
		case <-starts:
		case <-time.After(2 * time.Second):
			t.Fatal("workers not started")
		}
	}
	if s := p.Snapshot(); s.Executing != 3 || s.Assigned != 3 {
		t.Fatal(s)
	}
	wg.Add(1)
	go func() { defer wg.Done(); _, _ = p.Do(context.Background(), request(3)) }()
	waitQueue(t, p, 1)
	if _, err := p.Do(context.Background(), request(4)); !errors.Is(err, ErrQueueFull) {
		t.Fatal(err)
	}
	close(release)
	wg.Wait()
	for i := 0; i < 4096; i++ {
		_, err := p.Apply(contracts.AdminState{RunID: "r", EventID: strconv.Itoa(i), ServiceMultiplier: 1, Available: true})
		if err != nil {
			t.Fatal(err)
		}
	}
	if _, err := p.Apply(contracts.AdminState{RunID: "r", EventID: "overflow", ServiceMultiplier: 1, Available: true}); !errors.Is(err, ErrEventLimit) {
		t.Fatal(err)
	}
	if len(p.history) != 4096 {
		t.Fatal("unbounded history")
	}
	if _, err := p.Apply(contracts.AdminState{RunID: "r", EventID: "0", ServiceMultiplier: 1, Available: true}); err != nil {
		t.Fatal("history lost idempotency", err)
	}
	if err := p.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}
