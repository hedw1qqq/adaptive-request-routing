package router

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"
)

func TestReusedConnectionResetDoesNotReplay(t *testing.T) {
	var accepted atomic.Int64
	var firstConnection string
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		n := accepted.Add(1)
		_, _ = io.ReadAll(r.Body)
		if n == 1 {
			firstConnection = r.RemoteAddr
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write(responseBody())
			return
		}
		if n == 2 {
			if r.RemoteAddr != firstConnection {
				t.Error("failure fixture did not reuse connection")
			}
			conn, _, err := w.(http.Hijacker).Hijack()
			if err != nil {
				t.Error(err)
				return
			}
			_ = conn.Close()
			return
		}
		t.Error("physical replay reached upstream")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(responseBody())
	}))
	defer s.Close()
	b := newBalancer(t, 4096)
	h, err := New(configFor(s.URL), b, Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	if w := call(h, context.Background(), workBody()); w.Code != 200 {
		t.Fatal(w.Code, w.Body.String())
	}
	if w := call(h, context.Background(), workBody()); w.Code != 502 {
		t.Fatal(w.Code, w.Body.String())
	}
	if accepted.Load() != 2 || b.Snapshot().Inflight != 0 {
		t.Fatal("physical retry/accounting", accepted.Load())
	}
}

func TestRealClientDisconnectCancelsUpstreamAndDrains(t *testing.T) {
	started, stopped := make(chan struct{}), make(chan struct{})
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.ReadAll(r.Body)
		close(started)
		<-r.Context().Done()
		close(stopped)
	}))
	defer s.Close()
	b := newBalancer(t, 4096)
	events := make(chan Terminal, 1)
	h, err := New(configFor(s.URL), b, Options{OnTerminal: func(event Terminal) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	front := httptest.NewServer(h)
	defer front.Close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() {
		req, _ := http.NewRequestWithContext(ctx, "POST", front.URL+"/v1/work", bytes.NewReader(workBody()))
		req.Header.Set("Content-Type", "application/json")
		resp, err := http.DefaultClient.Do(req)
		if resp != nil {
			_ = resp.Body.Close()
		}
		done <- err
	}()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream not started")
	}
	cancel()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("disconnected call succeeded")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("client stuck")
	}
	select {
	case <-stopped:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream did not receive cancellation")
	}
	select {
	case event := <-events:
		if event.Outcome.Kind != "client_cancel" || event.Completion.Eligible {
			t.Fatal(event)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("router did not complete")
	}
	if b.Snapshot().Inflight != 0 {
		t.Fatal("reservation leak")
	}
}
