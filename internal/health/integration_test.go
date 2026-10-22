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

type httpPolicyProfile struct {
	policy  routing.PolicyID
	variant routing.Variant
}

func httpPolicyProfiles() []httpPolicyProfile {
	return []httpPolicyProfile{
		{routing.RoundRobin, routing.Default}, {routing.Random, routing.Default},
		{routing.LeastInflight, routing.Default}, {routing.P2CLIF, routing.Default},
		{routing.P2CEWMA, routing.Default}, {routing.P2CPeakEWMA, routing.Default},
		{routing.P2CPeakEWMA, routing.NoExplore}, {routing.P2CPeakEWMA, routing.WithAge},
		{routing.P2CDAE, routing.Default}, {routing.P2CDAE, routing.NoAge},
		{routing.P2CDAE, routing.Single}, {routing.P2CDAE, routing.NoExplore},
	}
}

func TestHTTPFaultEjectionAndReadinessRecovery(t *testing.T) {
	for _, profile := range httpPolicyProfiles() {
		t.Run(string(profile.policy)+"/"+string(profile.variant), func(t *testing.T) { httpFaultRecovery(t, profile) })
	}
}

func httpFaultRecovery(t *testing.T, profile httpPolicyProfile) {
	t.Helper()
	clock := &fakeClock{now: time.Unix(100, 0)}
	config, err := routing.ConfigFor(profile.policy, profile.variant)
	if err != nil {
		t.Fatal(err)
	}
	b, err := routing.New(config, []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{Clock: clock, RoutingSeed: 42})
	if err != nil {
		t.Fatal(err)
	}
	m, err := New(DefaultConfig(), b, Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		if err := m.Close(ctx); err != nil {
			t.Error(err)
		}
	})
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
	events := make(chan router.Terminal, 8)
	h, err := router.New(router.Config{RunID: "r", Endpoints: []router.Endpoint{{ID: "a", URL: data.URL}}, Deadline: 2 * time.Second, DialTimeout: 200 * time.Millisecond, MaxInflight: 4096, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}, m, router.Options{OnTerminal: func(e router.Terminal) { events <- e }})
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
	for i := 0; i < 6; i++ {
		select {
		case e := <-events:
			if e.CompleteError != nil || (i == 4 && (e.Reserved || e.Outcome.Attempted)) || (i != 4 && (!e.Reserved || !e.Outcome.Attempted)) {
				t.Fatal("terminal accounting", i, e)
			}
		default:
			t.Fatal("missing router terminal", i)
		}
	}
	if len(events) != 0 || m.Snapshot().Inflight != 0 {
		t.Fatal("extra terminal or retained lease")
	}
	if dataEvents.Load() != 5 {
		t.Fatal("health/rejection affected data counts", dataEvents.Load())
	}
}
