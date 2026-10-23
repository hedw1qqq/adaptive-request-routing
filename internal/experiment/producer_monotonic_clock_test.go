package experiment

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const monoTestEpoch = "0123456789abcdef0123456789abcdef"

func monoRequest(c *ProducerClock, id string, sent int64) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", "/clock/v1/monotonic-probe", strings.NewReader(fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"kind":"producer_monotonic_probe","run_id":"synthetic_test_fixture","probe_id":%q,"clock_source":"k6_go_monotonic_spike_v1","epoch_id":%q,"sent_source_ns":%d}`, id, monoTestEpoch, sent)))
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	c.ServeHTTP(w, r)
	return w
}

func monoFixture(t *testing.T) (*ProducerClock, MonotonicProducerAnchor, time.Time) {
	t.Helper()
	launch := time.Now().Add(-time.Second)
	c, err := NewMonotonicProducerClock("synthetic_test_fixture", launch)
	if err != nil {
		t.Fatal(err)
	}
	a := MonotonicProducerAnchor{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_monotonic_bound_anchor", RunID: "synthetic_test_fixture", Scenario: "work", ClockSource: "k6_go_monotonic_spike_v1", ClockModule: "k6/x/arrclock_spike", GoVersion: "go1.27.2", EpochID: monoTestEpoch, ScenarioStartNS: 5000, ObservedNS: 5100}
	for i := 0; i < 3; i++ {
		sent := int64(1000 + i*1000)
		calls := 0
		c.now = func() time.Time { calls++; return launch.Add(time.Duration(sent - 900 + int64(calls-1)*20)) }
		w := monoRequest(c, fmt.Sprintf("p%d", i), sent)
		if w.Code != 200 {
			t.Fatal(w.Code, w.Body.String())
		}
		a.ClockProbes = append(a.ClockProbes, MonotonicProducerProbe{fmt.Sprintf("p%d", i), sent, sent + 200})
	}
	c.now = time.Now
	return c, a, launch
}

func TestMonotonicClockExactConditionalBinding(t *testing.T) {
	c, a, launch := monoFixture(t)
	b, err := c.BindMonotonic(a, launch.Add(10000), 90*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if b.ConditionalLowerNS != 3920 || b.ConditionalUpperNS != 4100 || b.ConditionalIntervalWidthNS != 180 || b.Anchor.Origin.Sub(launch) != 90*time.Second+4010 || !monotonic(b.Anchor.Origin) {
		t.Fatalf("wrong ns model: %+v", b)
	}
	if b.ClockErrorBoundNS != nil || b.Anchor.Uncertainty != nil || b.H1Eligible || b.H2Eligible {
		t.Fatal("conditional interval promoted to accuracy")
	}
	if _, err = c.BindMonotonic(a, launch.Add(10000), 0); err == nil {
		t.Fatal("binding replay")
	}
	if monoRequest(c, "p0", 1000).Code != 409 {
		t.Fatal("bound clock reopened")
	}
	b.Producer.ClockProbes[0].SentSourceNS = 0
	if c.probes["p0"].sentNS != 1000 {
		t.Fatal("aliased ledger")
	}
}

func TestMonotonicClockRejectsContradictionsAndModes(t *testing.T) {
	for _, name := range []string{"source", "epoch", "backwards", "order", "missing", "unsafe", "marker", "receipt", "warmup", "legacy_mode"} {
		t.Run(name, func(t *testing.T) {
			c, a, launch := monoFixture(t)
			receipt := launch.Add(10000)
			warmup := time.Duration(0)
			switch name {
			case "source":
				a.ClockProbes[0].SentSourceNS++
			case "epoch":
				a.EpochID = strings.Repeat("a", 32)
			case "backwards":
				a.ClockProbes[0].ReceivedSourceNS = 999
			case "order":
				a.ClockProbes[1].SentSourceNS = 1100
			case "missing":
				a.ClockProbes = a.ClockProbes[:2]
			case "unsafe":
				a.ObservedNS = 1 << 53
			case "marker":
				a.ObservedNS = 20000
			case "receipt":
				receipt = receipt.Round(0)
			case "warmup":
				warmup = -1
			case "legacy_mode":
				c, _ = NewProducerClock(a.RunID, launch)
			}
			if _, err := c.BindMonotonic(a, receipt, warmup); err == nil {
				t.Fatal("invalid binding accepted")
			}
		})
	}
	c, a, launch := clockFixture(t)
	c.monotonicSource = true
	if _, err := c.Bind(a, launch.Add(time.Second), 0); err == nil {
		t.Fatal("legacy Bind accepts mono mode")
	}
}

func TestMonotonicClockStrictRequests(t *testing.T) {
	for _, name := range []string{"legacy", "method", "query", "mime", "duplicate", "null", "unsafe", "foreign", "extra", "order", "epoch_change", "backward_host"} {
		t.Run(name, func(t *testing.T) {
			c, _ := NewMonotonicProducerClock("synthetic_test_fixture", time.Now().Add(-time.Second))
			raw := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"kind":"producer_monotonic_probe","run_id":"synthetic_test_fixture","probe_id":"p0","clock_source":"k6_go_monotonic_spike_v1","epoch_id":%q,"sent_source_ns":1000}`, monoTestEpoch)
			path, method, mime := "/clock/v1/monotonic-probe", "POST", "application/json"
			switch name {
			case "legacy":
				path = "/clock/v1/probe"
			case "method":
				method = "GET"
			case "query":
				path += "?x=1"
			case "mime":
				mime = "text/plain"
			case "duplicate":
				raw = strings.Replace(raw, `"sent_source_ns":1000`, `"sent_source_ns":1000,"sent_source_ns":1000`, 1)
			case "null":
				raw = strings.Replace(raw, `"sent_source_ns":1000`, `"sent_source_ns":null`, 1)
			case "unsafe":
				raw = strings.Replace(raw, `"sent_source_ns":1000`, `"sent_source_ns":9007199254740992`, 1)
			case "foreign":
				raw = strings.Replace(raw, "synthetic_test_fixture", "foreign", 1)
			case "extra":
				raw = strings.Replace(raw, `"sent_source_ns":1000`, `"sent_source_ns":1000,"extra":0`, 1)
			case "order":
				raw = strings.Replace(raw, `"p0"`, `"p1"`, 1)
			case "epoch_change":
				if monoRequest(c, "p0", 1000).Code != 200 {
					t.Fatal("setup")
				}
				raw = strings.ReplaceAll(raw, monoTestEpoch, strings.Repeat("b", 32))
				raw = strings.Replace(raw, `"p0"`, `"p1"`, 1)
			case "backward_host":
				c.now = func() time.Time { return time.Now().Round(0) }
			}
			r := httptest.NewRequest(method, path, strings.NewReader(raw))
			r.Header.Set("Content-Type", mime)
			w := httptest.NewRecorder()
			c.ServeHTTP(w, r)
			if w.Code == 200 {
				t.Fatal("bad probe admitted")
			}
		})
	}
	c, _ := NewMonotonicProducerClock("synthetic_test_fixture", time.Now().Add(-time.Second))
	var wg sync.WaitGroup
	var mu sync.Mutex
	success := 0
	for i := 0; i < 8; i++ {
		wg.Go(func() {
			if monoRequest(c, "p0", 1000).Code == 200 {
				mu.Lock()
				success++
				mu.Unlock()
			}
		})
	}
	wg.Wait()
	if success != 1 {
		t.Fatal("concurrent replay", success)
	}
}

func TestMonotonicClockSourceDecoder(t *testing.T) {
	_, a, _ := monoFixture(t)
	raw, err := json.Marshal(a)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = DecodeMonotonicProducerAnchor(raw); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{
		strings.Replace(string(raw), `"iteration_index":0`, `"iteration_index":0,"iteration_index":0`, 1),
		strings.Replace(string(raw), `"scenario_start_ns":5000`, `"scenario_start_ns":null`, 1),
		strings.Replace(string(raw), `"scenario_start_ns":5000`, `"scenario_start_ns":9007199254740992`, 1),
		strings.Replace(string(raw), `"scenario_start_ns":5000`, `"scenario_start_ns":5000,"scenario_start_unix_ms":5`, 1),
		strings.Replace(string(raw), `"producer_monotonic_bound_anchor"`, `"producer_monotonic_anchor"`, 1),
		strings.Repeat(" ", 4097), string([]byte{0xff}),
	} {
		if _, err := DecodeMonotonicProducerAnchor([]byte(bad)); err == nil {
			t.Fatal("malformed source accepted", bad)
		}
	}
	legacy, _, _ := clockFixture(t)
	if monoRequest(legacy, "p0", 1000).Code == 200 {
		t.Fatal("legacy handler accepts ns path")
	}
}

func TestMonotonicClockLiveHTTP(t *testing.T) {
	epoch := time.Now()
	c, _ := NewMonotonicProducerClock("synthetic_test_fixture", epoch)
	server := httptest.NewServer(c)
	defer server.Close()
	client := &http.Client{Timeout: 2 * time.Second}
	a := MonotonicProducerAnchor{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_monotonic_bound_anchor", RunID: "synthetic_test_fixture", Scenario: "work", ClockSource: "k6_go_monotonic_spike_v1", ClockModule: "k6/x/arrclock_spike", GoVersion: "go1.27.2", EpochID: monoTestEpoch}
	for i := 0; i < 3; i++ {
		sent := time.Since(epoch).Nanoseconds()
		id := fmt.Sprintf("p%d", i)
		raw := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"kind":"producer_monotonic_probe","run_id":"synthetic_test_fixture","probe_id":%q,"clock_source":"k6_go_monotonic_spike_v1","epoch_id":%q,"sent_source_ns":%d}`, id, monoTestEpoch, sent)
		resp, err := client.Post(server.URL+"/clock/v1/monotonic-probe", "application/json", bytes.NewBufferString(raw))
		if err != nil {
			t.Fatal(err)
		}
		received := time.Since(epoch).Nanoseconds()
		var ack map[string]any
		err = json.NewDecoder(resp.Body).Decode(&ack)
		resp.Body.Close()
		if err != nil || schemas.Validate("producer-monotonic-ack", ack) != nil || resp.StatusCode != 200 || ack["acknowledged"] != true || ack["epoch_id"] != monoTestEpoch || ack["sent_source_ns"] != float64(sent) || ack["probe_id"] != id || ack["run_id"] != a.RunID {
			t.Fatal("ACK mismatch", ack, err)
		}
		a.ClockProbes = append(a.ClockProbes, MonotonicProducerProbe{id, sent, received})
	}
	a.ScenarioStartNS = time.Since(epoch).Nanoseconds()
	a.ObservedNS = time.Since(epoch).Nanoseconds()
	b, err := c.BindMonotonic(a, time.Now(), time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if dir := os.Getenv("ARR_MONOTONIC_CLOCK_FIXTURE_DIR"); dir != "" {
		if err := os.MkdirAll(dir, 0700); err != nil {
			t.Fatal(err)
		}
		for name, value := range map[string]any{"source.json": a, "binding.json": b} {
			raw, err := json.MarshalIndent(value, "", "  ")
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, name), append(raw, '\n'), 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
}
