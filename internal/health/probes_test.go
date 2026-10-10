package health

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestSchedulerCancelsOutstandingProbeWithoutEjection(t *testing.T) {
	c := DefaultConfig()
	c.Interval = 10 * time.Millisecond
	c.Timeout = 5 * time.Millisecond
	b, err := routing.New(routing.DefaultConfig(routing.RoundRobin), []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{})
	if err != nil {
		t.Fatal(err)
	}
	m, err := New(c, b, Options{})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	started := make(chan struct{})
	done := make(chan error, 1)
	go func() {
		done <- m.Run(ctx, func(probeContext context.Context, id routing.ReplicaID) (bool, error) {
			close(started)
			<-ctx.Done()
			return false, probeContext.Err()
		})
	}()
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("scheduler did not start")
	}
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("probe goroutine leaked")
	}
	if s := row(m); !s.Available || s.ActiveFailures != 0 || s.ProbePending {
		t.Fatal("scheduler cancel counted failure", s)
	}
	if err := m.Run(context.Background(), func(context.Context, routing.ReplicaID) (bool, error) { return true, nil }); !errors.Is(err, ErrRunStarted) {
		t.Fatal(err)
	}
	if err := m.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}
func TestHTTPReadinessAndTransportTimeout(t *testing.T) {
	var count atomic.Int64
	var ready atomic.Bool
	ready.Store(true)
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		count.Add(1)
		if r.URL.Path != "/readyz" || r.Method != "GET" {
			t.Error("not readiness")
		}
		if !ready.Load() {
			w.WriteHeader(503)
		}
		_, _ = io.WriteString(w, "ready\n")
	}))
	defer s.Close()
	p, err := NewHTTPProber(map[routing.ReplicaID]string{"a": s.URL}, 50*time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close()
	if ok, err := p.Probe(context.Background(), "a"); err != nil || !ok {
		t.Fatal(ok, err)
	}
	ready.Store(false)
	if ok, err := p.Probe(context.Background(), "a"); err != nil || ok {
		t.Fatal(ok, err)
	}
	if count.Load() != 2 {
		t.Fatal(count.Load())
	}
	if _, err := p.Probe(context.Background(), "missing"); !errors.Is(err, routing.ErrUnknownReplica) {
		t.Fatal(err)
	}
	blocked := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() }))
	defer blocked.Close()
	p2, err := NewHTTPProber(map[routing.ReplicaID]string{"a": blocked.URL}, 20*time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	defer p2.Close()
	if ok, err := p2.Probe(context.Background(), "a"); ok || !errors.Is(err, context.DeadlineExceeded) {
		t.Fatal(ok, err)
	}
}
func TestHealthCloseTimeoutStillAllowsCompletion(t *testing.T) {
	m, b, _ := setup(t)
	l, err := m.Pick()
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := m.Close(ctx); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	if _, err := m.Pick(); !errors.Is(err, routing.ErrClosed) {
		t.Fatal(err)
	}
	if _, err := m.Complete(l, routing.Outcome{Attempted: true, Kind: routing.TransportError}); err != nil {
		t.Fatal(err)
	}
	if b.Snapshot().Inflight != 0 || row(m).PassiveFailures != 0 {
		t.Fatal("closed health learned or leaked")
	}
}
