package router

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestResponseBodyDeadlineAndUnblockedAccounting(t *testing.T) {
	started := make(chan struct{})
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.ReadAll(r.Body)
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"schema_version":1,`)
		w.(http.Flusher).Flush()
		close(started)
		<-r.Context().Done()
	}))
	defer s.Close()
	b := newBalancer(t, 4096)
	c := configFor(s.URL)
	c.Deadline = 500 * time.Millisecond
	c.DialTimeout = 50 * time.Millisecond
	events := make(chan Terminal, 1)
	h, err := New(c, b, Options{OnTerminal: func(event Terminal) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	done := make(chan *httptest.ResponseRecorder, 1)
	go func() { done <- call(h, context.Background(), workBody()) }()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("body not started")
	}
	// A direct Pick/Complete must proceed while transport waits for body bytes.
	lease, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	if _, err := b.Complete(lease, routing.Outcome{Kind: routing.NotSent}); err != nil {
		t.Fatal(err)
	}
	select {
	case w := <-done:
		if w.Code != 504 {
			t.Fatal(w.Code, w.Body.String())
		}
	case <-time.After(2 * time.Second):
		t.Fatal("body read exceeded deadline")
	}
	if event := <-events; event.Outcome.Kind != routing.Deadline || !event.Outcome.Attempted || event.CompleteError != nil {
		t.Fatal(event)
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("body read leaked lease")
	}
}

type failedClientWriter struct {
	header http.Header
	status int
}

func (w *failedClientWriter) Header() http.Header       { return w.header }
func (w *failedClientWriter) WriteHeader(status int)    { w.status = status }
func (w *failedClientWriter) Write([]byte) (int, error) { return 0, io.ErrClosedPipe }
func TestFailedClientWriteOccursAfterComplete(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(responseBody())
	}))
	defer s.Close()
	b := newBalancer(t, 4096)
	events := make(chan Terminal, 1)
	h, err := New(configFor(s.URL), b, Options{OnTerminal: func(event Terminal) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	req := httptest.NewRequest("POST", "/v1/work", bytes.NewReader(workBody()))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Idempotency-Key", "client-must-not-be-forwarded")
	w := &failedClientWriter{header: make(http.Header)}
	h.ServeHTTP(w, req)
	if event := <-events; event.CompleteError != nil || event.Outcome.Kind != routing.Success || b.Snapshot().Inflight != 0 {
		t.Fatal(event)
	}
}
