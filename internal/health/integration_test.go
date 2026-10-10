package health

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestHTTPFaultEjectionAndReadinessRecovery(t *testing.T) {
	m, _, clock := setup(t)
	var dataEvents atomic.Int64
	p, err := replica.New(replica.Config{ID: "a", RunID: "r", Workers: 1, QueueCapacity: 1, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: time.Millisecond, Short: time.Millisecond, Long: time.Millisecond, ResponseBytes: 256}}, replica.Options{OnTerminal: func(replica.Event) { dataEvents.Add(1) }})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	data := httptest.NewServer(replica.DataHandler(p))
	defer data.Close()
	admin := httptest.NewServer(replica.AdminHandler(p))
	defer admin.Close()
	h, err := router.New(router.Config{RunID: "r", Endpoints: []router.Endpoint{{ID: "a", URL: data.URL}}, Deadline: 2 * time.Second, DialTimeout: 200 * time.Millisecond, MaxInflight: 4096, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}, m, router.Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	prober, err := NewHTTPProber(map[routing.ReplicaID]string{"a": admin.URL}, 100*time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	defer prober.Close()
	readyProbe := func() {
		t.Helper()
		token, err := m.BeginProbe("a")
		if err != nil {
			t.Fatal(err)
		}
		success, err := prober.Probe(context.Background(), "a")
		if err != nil {
			t.Fatal(err)
		}
		if err := m.FinishProbe(token, success); err != nil {
			t.Fatal(err)
		}
	}
	call := func(index uint64) *httptest.ResponseRecorder {
		t.Helper()
		body, _ := json.Marshal(contracts.WorkRequest{SchemaVersion: 1, RunID: "r", RequestID: "r:" + strconv.FormatUint(index, 10), WorkIndex: index, WorkClass: "short"})
		req := httptest.NewRequest("POST", "/v1/work", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		return w
	}
	state := func(event string, fail float64) {
		t.Helper()
		body, _ := json.Marshal(contracts.AdminState{RunID: "r", EventID: event, ServiceMultiplier: 1, Available: true, FailProbability: fail})
		req, _ := http.NewRequest("PUT", admin.URL+"/admin/v1/state", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = io.Copy(io.Discard, resp.Body)
		_ = resp.Body.Close()
		if resp.StatusCode != 200 {
			t.Fatal(resp.StatusCode)
		}
	}
	if w := call(0); w.Code != 200 {
		t.Fatal(w.Code)
	}
	state("fault", 1)
	for i := uint64(1); i <= 3; i++ {
		if w := call(i); w.Code != 500 {
			t.Fatal(w.Code, w.Body.String())
		}
	}
	if w := call(4); w.Code != 503 || !strings.Contains(w.Body.String(), "no_healthy") {
		t.Fatal(w.Code, w.Body.String())
	}
	state("recover", 0)
	readyProbe()
	if row(m).Available {
		t.Fatal("cooldown ignored")
	}
	clock.advance(2 * time.Second)
	readyProbe()
	readyProbe()
	if w := call(5); w.Code != 200 {
		t.Fatal(w.Code, w.Body.String())
	}
	if err := p.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if dataEvents.Load() != 5 {
		t.Fatal("health/rejection affected data counts", dataEvents.Load())
	}
}
