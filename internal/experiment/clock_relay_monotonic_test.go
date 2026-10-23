package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func monotonicRelayBody(index int, sent int64) string {
	return fmt.Sprintf(`{ "schema_version":1,"protocol_version":2,"kind":"producer_monotonic_probe","run_id":%q,"probe_id":"p%d","clock_source":"k6_go_monotonic_spike_v1","epoch_id":%q,"sent_source_ns":%d }`, streamRun, index, monoTestEpoch, sent)
}

func TestMonotonicRelayRoundTripAndHostBinding(t *testing.T) {
	ctx := relayTestContext(t)
	relay, err := NewMonotonicClockRelay(ctx, streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer relay.Close()
	probe := httptest.NewServer(relay.ProbeHandler())
	defer probe.Close()
	control := httptest.NewServer(relay.ControlHandler())
	defer control.Close()
	status, body := relayRequest(t, ctx, control.Client(), "GET", control.URL+"/relay/v1/ready", relayTestToken, "")
	var ready map[string]any
	if status != 200 || json.Unmarshal(body, &ready) != nil || len(ready) != 5 || ready["clock_source"] != monotonicProducerSource {
		t.Fatal("wrong explicit ready", string(body))
	}
	clock, err := NewMonotonicProducerClock(streamRun, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	forward := make(chan error, 1)
	go func() { forward <- RunClockForwarder(ctx, control.URL, streamRun, relayTestToken, clock) }()
	start := time.Now()
	var source MonotonicProducerAnchor
	source = MonotonicProducerAnchor{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_monotonic_bound_anchor", RunID: streamRun, Scenario: "work", ClockSource: monotonicProducerSource, ClockModule: "k6/x/arrclock_spike", GoVersion: "go1.27.2", EpochID: monoTestEpoch}
	for i := 0; i < 3; i++ {
		sent := time.Since(start).Nanoseconds()
		raw := monotonicRelayBody(i, sent)
		status, reply := relayRequest(t, ctx, probe.Client(), "POST", probe.URL+"/clock/v1/monotonic-probe", relayTestToken, raw)
		received := time.Since(start).Nanoseconds()
		var ack map[string]any
		if status != 200 || json.Unmarshal(reply, &ack) != nil || ack["epoch_id"] != monoTestEpoch || ack["sent_source_ns"] != float64(sent) {
			t.Fatal(status, string(reply))
		}
		source.ClockProbes = append(source.ClockProbes, MonotonicProducerProbe{fmt.Sprintf("p%d", i), sent, received})
	}
	if err := <-forward; err != nil {
		t.Fatal(err)
	}
	source.ScenarioStartNS = time.Since(start).Nanoseconds()
	source.ObservedNS = time.Since(start).Nanoseconds()
	binding, err := clock.BindMonotonic(source, time.Now(), 0)
	if err != nil || binding.ClockErrorBoundNS != nil || binding.H1Eligible || binding.H2Eligible {
		t.Fatal(binding, err)
	}
}

func TestMonotonicRelayRawBytesAndACKGuards(t *testing.T) {
	ctx := relayTestContext(t)
	relay, _ := NewMonotonicClockRelay(ctx, streamRun, relayTestToken)
	defer relay.Close()
	probe := httptest.NewServer(relay.ProbeHandler())
	defer probe.Close()
	control := httptest.NewServer(relay.ControlHandler())
	defer control.Close()
	raw := monotonicRelayBody(0, 123)
	done := make(chan []byte, 1)
	go func() {
		code, b := relayRequest(t, ctx, probe.Client(), "POST", probe.URL+"/clock/v1/monotonic-probe", relayTestToken, raw)
		if code != 200 {
			t.Error(code, string(b))
		}
		done <- b
	}()
	code, pulled := relayRequest(t, ctx, control.Client(), "GET", control.URL+"/relay/v1/next", relayTestToken, "")
	if code != 200 || string(pulled) != raw {
		t.Fatal("original probe bytes changed", code, string(pulled))
	}
	var p map[string]any
	_ = json.Unmarshal(pulled, &p)
	p["acknowledged"] = true
	p["epoch_id"] = strings.Repeat("b", 32)
	bad, _ := json.Marshal(p)
	if code, _ := relayRequest(t, ctx, control.Client(), "POST", control.URL+"/relay/v1/ack", relayTestToken, string(bad)); code == 204 {
		t.Fatal("foreign ACK accepted")
	}
	p["epoch_id"] = monoTestEpoch
	good, _ := json.MarshalIndent(p, "", " ")
	if code, _ := relayRequest(t, ctx, control.Client(), "POST", control.URL+"/relay/v1/ack", relayTestToken, string(good)); code != 204 {
		t.Fatal(code)
	}
	if reply := <-done; !bytes.Equal(reply, good) {
		t.Fatal("ACK reserialized")
	}
	if code, _ := relayRequest(t, ctx, control.Client(), "POST", control.URL+"/relay/v1/ack", relayTestToken, string(good)); code == 204 {
		t.Fatal("ACK replay")
	}
	if code, _ := relayRequest(t, ctx, probe.Client(), "POST", probe.URL+"/clock/v1/monotonic-probe", relayTestToken, strings.Replace(monotonicRelayBody(1, 124), monoTestEpoch, strings.Repeat("b", 32), 1)); code == 200 {
		t.Fatal("epoch changed")
	}
}

func TestMonotonicRelayStrictModeAndCancellation(t *testing.T) {
	for _, name := range []string{"legacy", "token", "null", "unsafe", "extra", "source", "order"} {
		t.Run(name, func(t *testing.T) {
			ctx := relayTestContext(t)
			r, _ := NewMonotonicClockRelay(ctx, streamRun, relayTestToken)
			defer r.Close()
			raw := monotonicRelayBody(0, 1)
			path, token := "/clock/v1/monotonic-probe", relayTestToken
			switch name {
			case "legacy":
				path = "/clock/v1/probe"
			case "token":
				token = "wrong"
			case "null":
				raw = strings.Replace(raw, `"sent_source_ns":1`, `"sent_source_ns":null`, 1)
			case "unsafe":
				raw = strings.Replace(raw, `"sent_source_ns":1`, `"sent_source_ns":9007199254740992`, 1)
			case "extra":
				raw = strings.Replace(raw, `"sent_source_ns":1`, `"sent_source_ns":1,"sent_unix_ms":1`, 1)
			case "source":
				raw = strings.Replace(raw, monotonicProducerSource, "other", 1)
			case "order":
				raw = monotonicRelayBody(1, 1)
			}
			req := httptest.NewRequest("POST", path, strings.NewReader(raw))
			req.Header.Set("Content-Type", "application/json")
			req.Header.Set("Authorization", "Bearer "+token)
			w := httptest.NewRecorder()
			r.ProbeHandler().ServeHTTP(w, req)
			if w.Code == 200 {
				t.Fatal("bad probe admitted")
			}
		})
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	r, _ := NewMonotonicClockRelay(ctx, streamRun, relayTestToken)
	server := httptest.NewServer(r.ProbeHandler())
	defer server.Close()
	done := make(chan struct{})
	go func() {
		defer close(done)
		req, _ := http.NewRequest("POST", server.URL+"/clock/v1/monotonic-probe", strings.NewReader(monotonicRelayBody(0, 1)))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Authorization", "Bearer "+relayTestToken)
		res, err := server.Client().Do(req)
		if err == nil {
			res.Body.Close()
		}
	}()
	select {
	case <-r.offers:
	case <-ctx.Done():
		t.Fatal("no pending offer")
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	select {
	case <-done:
	case <-ctx.Done():
		t.Fatal("pending producer not joined")
	}
}
