package router

import (
	"context"
	"testing"
	"time"
)

func TestExpiredDeadlineBeforeAttemptIs504(t *testing.T) {
	b := newBalancer(t, 4096)
	events := make(chan Terminal, 1)
	h, err := New(configFor("http://127.0.0.1:1"), b, Options{OnTerminal: func(event Terminal) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	ctx, cancel := context.WithDeadline(context.Background(), time.Now().Add(-time.Second))
	defer cancel()
	w := call(h, ctx, workBody())
	event := <-events
	if w.Code != 504 || event.Outcome.Attempted || event.Completion.Eligible || b.Snapshot().Inflight != 0 {
		t.Fatal(w.Code, event)
	}
}
