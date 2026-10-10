package router

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func workBody() []byte {
	return []byte(`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short"}`)
}
func responseBody() []byte {
	data, _ := json.Marshal(contracts.WorkResponse{SchemaVersion: 1, RunID: "r", RequestID: "r:0", ReplicaID: "a", Result: strings.Repeat("x", 256)})
	return data
}
func errorBody(code string) []byte {
	req, id := "r:0", "a"
	data, _ := json.Marshal(contracts.ErrorResponse{SchemaVersion: 1, ErrorCode: code, RequestID: &req, ReplicaID: &id})
	return data
}
func newBalancer(t *testing.T, cap int) *routing.Balancer {
	t.Helper()
	c := routing.DefaultConfig(routing.RoundRobin)
	c.MaxInflight = cap
	b, err := routing.New(c, []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		if err := b.Close(ctx); err != nil {
			t.Error(err)
		}
	})
	return b
}
func configFor(url string) Config {
	return Config{RunID: "r", Endpoints: []Endpoint{{ID: "a", URL: url}}, Deadline: 2 * time.Second, DialTimeout: 200 * time.Millisecond, MaxInflight: 4096, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}
}
func call(h http.Handler, ctx context.Context, body []byte) *httptest.ResponseRecorder {
	req := httptest.NewRequest("POST", "/v1/work", bytes.NewReader(body)).WithContext(ctx)
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req)
	return w
}

func TestSingleAttemptStatusMappingAndDrain(t *testing.T) {
	cases := []struct {
		name             string
		upstream, status int
		body             []byte
		kind             routing.OutcomeKind
	}{
		{"success", 200, 200, responseBody(), routing.Success},
		{"queue", 503, 503, errorBody("queue_full"), routing.QueueFull},
		{"failure", 500, 500, errorBody("upstream_5xx"), routing.UpstreamFailure},
		{"unavailable", 503, 503, errorBody("unavailable"), routing.UpstreamFailure},
		{"wrong_id", 200, 502, bytes.Replace(responseBody(), []byte(`"r:0"`), []byte(`"r:1"`), 1), routing.InvalidResponse},
		{"wrong_result", 200, 502, bytes.Replace(responseBody(), []byte(strings.Repeat("x", 256)), []byte("wrong"), 1), routing.InvalidResponse},
		{"malformed", 200, 502, []byte(`{"schema_version":1}`), routing.InvalidResponse},
		{"unknown_field", 200, 502, bytes.Replace(responseBody(), []byte(`"schema_version":1`), []byte(`"schema_version":1,"unknown":0`), 1), routing.InvalidResponse},
		{"oversized", 200, 502, []byte(strings.Repeat("x", 32769)), routing.InvalidResponse},
		{"redirect", 307, 502, responseBody(), routing.InvalidResponse},
	}
	for _, tt := range cases {
		t.Run(tt.name, func(t *testing.T) {
			var count atomic.Int64
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				count.Add(1)
				if r.Method != "POST" || r.URL.Path != "/v1/work" {
					t.Error("wrong attempt")
				}
				body, _ := io.ReadAll(r.Body)
				if !bytes.Equal(body, workBody()) {
					t.Error("body changed")
				}
				w.Header().Set("Content-Type", "application/json")
				w.Header().Set("Location", "/v1/work")
				w.WriteHeader(tt.upstream)
				_, _ = w.Write(tt.body)
			}))
			defer s.Close()
			b := newBalancer(t, 4096)
			events := make(chan Terminal, 1)
			h, err := New(configFor(s.URL), b, Options{OnTerminal: func(event Terminal) { events <- event }})
			if err != nil {
				t.Fatal(err)
			}
			defer h.CloseIdleConnections()
			w := call(h, context.Background(), workBody())
			if w.Code != tt.status {
				t.Fatal(w.Code, w.Body.String())
			}
			event := <-events
			if event.Outcome.Kind != tt.kind || !event.Outcome.Attempted || event.CompleteError != nil || !event.Completion.Eligible {
				t.Fatal(event)
			}
			if count.Load() != 1 || b.Snapshot().Inflight != 0 {
				t.Fatal("attempt/lease count", count.Load(), b.Snapshot())
			}
		})
	}
}

func TestValidationAndAdmissionDoNotSend(t *testing.T) {
	var calls atomic.Int64
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { calls.Add(1) }))
	defer s.Close()
	b := newBalancer(t, 1)
	h, err := New(configFor(s.URL), b, Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	for _, bad := range [][]byte{[]byte(`{"schema_version":1}`), bytes.Replace(workBody(), []byte(`"work_index":0`), []byte(`"work_index":0,"work_index":1`), 1), bytes.Replace(workBody(), []byte(`"r"`), []byte(`"other"`), 1), []byte(strings.Repeat("x", 4097))} {
		w := call(h, context.Background(), bad)
		if w.Code != 400 && w.Code != 413 {
			t.Fatal(w.Code)
		}
	}
	l, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	w := call(h, context.Background(), workBody())
	if w.Code != 503 || !strings.Contains(w.Body.String(), "router_overload") {
		t.Fatal(w.Code, w.Body.String())
	}
	_, _ = b.Complete(l, routing.Outcome{Kind: routing.NotSent})
	if err := b.SetAvailable("a", false); err != nil {
		t.Fatal(err)
	}
	w = call(h, context.Background(), workBody())
	if w.Code != 503 || !strings.Contains(w.Body.String(), "no_healthy") {
		t.Fatal(w.Code, w.Body.String())
	}
	if calls.Load() != 0 || b.Snapshot().Inflight != 0 {
		t.Fatal("invalid admission reached network")
	}
}

func TestDeadlineAndClientCancellationReleaseUpstream(t *testing.T) {
	for _, cancelClient := range []bool{false, true} {
		t.Run(map[bool]string{false: "deadline", true: "client_cancel"}[cancelClient], func(t *testing.T) {
			started := make(chan struct{})
			stopped := make(chan struct{})
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				_, _ = io.ReadAll(r.Body)
				close(started)
				<-r.Context().Done()
				close(stopped)
			}))
			defer s.Close()
			b := newBalancer(t, 4096)
			c := configFor(s.URL)
			c.Deadline = 100 * time.Millisecond
			events := make(chan Terminal, 1)
			h, err := New(c, b, Options{OnTerminal: func(event Terminal) { events <- event }})
			if err != nil {
				t.Fatal(err)
			}
			defer h.CloseIdleConnections()
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			done := make(chan *httptest.ResponseRecorder, 1)
			go func() { done <- call(h, ctx, workBody()) }()
			select {
			case <-started:
			case <-time.After(2 * time.Second):
				t.Fatal("not started")
			}
			if cancelClient {
				cancel()
			}
			var w *httptest.ResponseRecorder
			select {
			case w = <-done:
			case <-time.After(2 * time.Second):
				t.Fatal("not canceled")
			}
			event := <-events
			want := routing.Deadline
			status := 504
			if cancelClient {
				want = routing.ClientCancel
				status = 502
			}
			if w.Code != status || event.Outcome.Kind != want || event.Completion.Eligible == cancelClient {
				t.Fatal(w.Code, event)
			}
			select {
			case <-stopped:
			case <-time.After(2 * time.Second):
				t.Fatal("server work still running")
			}
			if b.Snapshot().Inflight != 0 {
				t.Fatal("reservation leak")
			}
		})
	}
}

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

type brokenBody struct{}

func (brokenBody) Read([]byte) (int, error) { return 0, io.ErrUnexpectedEOF }
func (brokenBody) Close() error             { return nil }
func TestReadErrorAndTransportFailureCompleteOnce(t *testing.T) {
	for _, readError := range []bool{false, true} {
		b := newBalancer(t, 4096)
		var calls int
		events := make(chan Terminal, 1)
		rt := roundTripFunc(func(r *http.Request) (*http.Response, error) {
			calls++
			if r.GetBody != nil || r.Header.Get("Idempotency-Key") != "" || r.ContentLength == 0 {
				t.Error("replayable request")
			}
			if !readError {
				return nil, errors.New("reset")
			}
			return &http.Response{StatusCode: 200, Header: http.Header{"Content-Type": []string{"application/json"}}, Body: brokenBody{}}, nil
		})
		h, err := New(configFor("http://127.0.0.1:1"), b, Options{Transport: rt, OnTerminal: func(event Terminal) { events <- event }})
		if err != nil {
			t.Fatal(err)
		}
		w := call(h, context.Background(), workBody())
		event := <-events
		if w.Code != 502 || event.Outcome.Kind != routing.TransportError || event.CompleteError != nil || calls != 1 || b.Snapshot().Inflight != 0 {
			t.Fatal(w.Code, event, calls)
		}
	}
}

type cancelAfterPick struct {
	*routing.Balancer
	cancel    context.CancelFunc
	completed int
}

func (a *cancelAfterPick) Pick() (*routing.Lease, error) {
	l, err := a.Balancer.Pick()
	a.cancel()
	return l, err
}
func (a *cancelAfterPick) Complete(l *routing.Lease, o routing.Outcome) (routing.Completion, error) {
	a.completed++
	return a.Balancer.Complete(l, o)
}
func TestCanceledAfterReservationIsNotSent(t *testing.T) {
	b := newBalancer(t, 4096)
	ctx, cancel := context.WithCancel(context.Background())
	a := &cancelAfterPick{Balancer: b, cancel: cancel}
	events := make(chan Terminal, 1)
	h, err := New(configFor("http://127.0.0.1:1"), a, Options{Transport: roundTripFunc(func(*http.Request) (*http.Response, error) {
		t.Error("attempt sent after cancellation")
		return nil, errors.New("unexpected")
	}), OnTerminal: func(event Terminal) { events <- event }})
	if err != nil {
		t.Fatal(err)
	}
	w := call(h, ctx, workBody())
	event := <-events
	if w.Code != 502 || event.Outcome.Attempted || event.Outcome.Kind != routing.NotSent || event.Completion.Eligible || event.CompleteError != nil || a.completed != 1 || b.Snapshot().Inflight != 0 {
		t.Fatal(w.Code, event, a.completed)
	}
}

func TestConfigurationRejectsUnknownDuplicateAndCredentialEndpoints(t *testing.T) {
	b := newBalancer(t, 4096)
	for _, edit := range []func(*Config){func(c *Config) { c.Endpoints = nil }, func(c *Config) { c.Endpoints[0].ID = "unknown" }, func(c *Config) { c.Endpoints = append(c.Endpoints, c.Endpoints[0]) }, func(c *Config) { c.Endpoints[0].URL = "http://user:password@localhost:8081" }, func(c *Config) { c.Endpoints[0].URL = "https://localhost:8081" }, func(c *Config) { c.Deadline = 0 }, func(c *Config) { c.RequestLimit = 0 }, func(c *Config) { c.WorkloadProfile = "oracle" }} {
		c := configFor("http://127.0.0.1:1")
		edit(&c)
		if h, err := New(c, b, Options{}); err == nil {
			h.CloseIdleConnections()
			t.Fatal("invalid config accepted", c)
		}
	}
}
