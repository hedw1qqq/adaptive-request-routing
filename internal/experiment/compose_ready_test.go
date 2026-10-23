package experiment

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"
)

func TestComposeReadinessExactEchoAndPolling(t *testing.T) {
	var polls atomic.Int32
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/readyz" {
			t.Error("wrong data/readiness route", r.URL.Path)
		}
		if polls.Add(1) == 1 {
			w.WriteHeader(503)
			return
		}
		_, _ = w.Write([]byte("ready\n"))
	}))
	defer app.Close()
	token := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
	relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/relay/v1/ready" || r.Header.Get("Authorization") != "Bearer "+token {
			t.Error("relay identity/auth mismatch")
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"schema_version": 1, "protocol_version": 2, "run_id": "ready_run", "ready": true})
	}))
	defer relay.Close()
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if err := waitComposeReadiness(ctx, []AdminTarget{{ID: "replica-1", Origin: app.URL}}, app.URL, relay.URL, "ready_run", token); err != nil {
		t.Fatal(err)
	}
	if polls.Load() < 3 {
		t.Fatal("router or replica readiness skipped")
	}
}

func TestComposeReadinessForeignRelayOrCancellationRejected(t *testing.T) {
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write([]byte("ready\n")) }))
	defer app.Close()
	for _, body := range []string{`{"schema_version":1,"protocol_version":2,"run_id":"foreign","ready":true}`, `{"schema_version":1,"protocol_version":2,"run_id":"ready_run","ready":true,"extra":1}`} {
		relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(body))
		}))
		ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
		if err := waitComposeReadiness(ctx, nil, app.URL, relay.URL, "ready_run", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"); err == nil {
			t.Fatal("foreign/invalid relay certified")
		}
		cancel()
		relay.Close()
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := waitComposeReadiness(ctx, nil, app.URL, app.URL, "ready_run", ""); err == nil {
		t.Fatal("canceled/uncredentialed readiness accepted")
	}
}

func TestComposeMonotonicReadinessExplicitMode(t *testing.T) {
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write([]byte("ready\n")) }))
	defer app.Close()
	for _, name := range []string{"valid", "legacy", "foreign_source", "extra"} {
		body := map[string]any{"schema_version": 1, "protocol_version": 2, "run_id": "ready_run", "ready": true, "clock_source": monotonicProducerSource}
		switch name {
		case "legacy":
			delete(body, "clock_source")
		case "foreign_source":
			body["clock_source"] = "other"
		case "extra":
			body["extra"] = true
		}
		relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(body)
		}))
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		err := waitComposeReadiness(ctx, nil, app.URL, relay.URL, "ready_run", relayTestToken, true)
		if (err == nil) != (name == "valid") {
			t.Fatal(name, err)
		}
		if name == "valid" {
			if err := waitComposeReadiness(ctx, nil, app.URL, relay.URL, "ready_run", relayTestToken); err == nil {
				t.Fatal("legacy accepted mono readiness")
			}
		}
		cancel()
		relay.Close()
	}
}
