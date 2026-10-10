package experiment

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func clockRequest(c *ProducerClock, id string, sent int64) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", "/clock/v1/probe", strings.NewReader(fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":"synthetic_test_fixture","probe_id":%q,"sent_unix_ms":%d}`, id, sent)))
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	c.ServeHTTP(w, r)
	return w
}

func clockFixture(t *testing.T) (*ProducerClock, ProducerAnchor, time.Time) {
	t.Helper()
	launch := time.Now().Add(-time.Second)
	c, err := NewProducerClock("synthetic_test_fixture", launch)
	if err != nil {
		t.Fatal(err)
	}
	a := ProducerAnchor{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_anchor", RunID: "synthetic_test_fixture", Scenario: "work", ScenarioStartUnixMS: 1010, ObservedUnixMS: 1011}
	for i := 0; i < 3; i++ {
		// Independent fake producer epoch; host wall UTC is deliberately unrelated.
		sent := int64(1000 + i*2)
		h := launch.Add(time.Duration(sent-1000) * time.Millisecond)
		calls := 0
		c.now = func() time.Time { calls++; return h.Add(time.Duration(calls-1) * time.Millisecond) }
		w := clockRequest(c, fmt.Sprintf("p%d", i), sent)
		if w.Code != 200 {
			t.Fatal(w.Code, w.Body.String())
		}
		a.ClockProbes = append(a.ClockProbes, ProducerProbe{ProbeID: fmt.Sprintf("p%d", i), SentUnixMS: sent, ReceivedUnixMS: sent + 2})
	}
	c.now = time.Now
	return c, a, launch
}

func TestProducerClockConditionalBinding(t *testing.T) {
	c, a, launch := clockFixture(t)
	b, err := c.Bind(a, time.Now(), 90*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if b.Anchor.Uncertainty != nil || b.ClockErrorBoundNS != nil || b.H1Eligible || b.H2Eligible {
		t.Fatal("unknown accuracy converted to claim", b)
	}
	if b.ConditionalLowerNS != int64(7*time.Millisecond) || b.ConditionalUpperNS != int64(12*time.Millisecond) || b.ConditionalIntervalWidthNS != int64(5*time.Millisecond) {
		t.Fatal("wrong causal bounds", b)
	}
	if b.Anchor.Origin.Sub(launch) != 90*time.Second+9500*time.Microsecond || b.Anchor.Origin == b.Anchor.Origin.Round(0) {
		t.Fatal("host monotonic origin lost", b.Anchor)
	}
	if _, err := c.Bind(a, time.Now(), 0); err == nil {
		t.Fatal("second binding accepted")
	}
	if clockRequest(c, "p0", 1000).Code != 409 {
		t.Fatal("bound ledger reopened")
	}
	writeProducerFixture(t, "synthetic", a, b)
	// Returned data cannot mutate the owned ledger or retained source.
	b.Producer.ClockProbes[0].SentUnixMS = 0
	if c.probes["p0"].sentMS != 1000 {
		t.Fatal("returned slice aliases ledger")
	}
}

func TestProducerClockRequestRejection(t *testing.T) {
	for _, tc := range []struct {
		name, method, path, content, body string
		code                              int
	}{
		{"method", "GET", "/clock/v1/probe", "application/json", `{}`, 405},
		{"path", "POST", "/wrong", "application/json", `{}`, 404},
		{"query", "POST", "/clock/v1/probe?x=1", "application/json", `{}`, 404},
		{"mime", "POST", "/clock/v1/probe", "text/plain", `{}`, 415},
		{"large", "POST", "/clock/v1/probe", "application/json", strings.Repeat("x", 4097), 400},
		{"utf8", "POST", "/clock/v1/probe", "application/json", string([]byte{0xff}), 400},
		{"duplicate", "POST", "/clock/v1/probe", "application/json", `{"run_id":"x","run_id":"x"}`, 400},
		{"case", "POST", "/clock/v1/probe", "application/json", `{"Schema_version":1,"protocol_version":2,"run_id":"synthetic_test_fixture","probe_id":"p0","sent_unix_ms":1000}`, 400},
		{"null", "POST", "/clock/v1/probe", "application/json", `{"schema_version":1,"protocol_version":2,"run_id":"synthetic_test_fixture","probe_id":"p0","sent_unix_ms":null}`, 400},
		{"foreign", "POST", "/clock/v1/probe", "application/json", `{"schema_version":1,"protocol_version":2,"run_id":"foreign","probe_id":"p0","sent_unix_ms":1000}`, 400},
		{"id", "POST", "/clock/v1/probe", "application/json", `{"schema_version":1,"protocol_version":2,"run_id":"synthetic_test_fixture","probe_id":"p3","sent_unix_ms":1000}`, 400},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, _ := NewProducerClock("synthetic_test_fixture", time.Now())
			r := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
			r.Header.Set("Content-Type", tc.content)
			w := httptest.NewRecorder()
			c.ServeHTTP(w, r)
			if w.Code != tc.code {
				t.Fatal(w.Code, w.Body.String())
			}
			if len(c.probes) != 0 {
				t.Fatal("invalid request reserved probe")
			}
		})
	}
	c, _ := NewProducerClock("synthetic_test_fixture", time.Now())
	if clockRequest(c, "p0", 1000).Code != 200 || clockRequest(c, "p0", 1000).Code != 409 {
		t.Fatal("probe replay")
	}
}

func TestProducerClockConcurrentProbe(t *testing.T) {
	c, _ := NewProducerClock("synthetic_test_fixture", time.Now())
	var wg sync.WaitGroup
	codes := make(chan int, 20)
	for i := 0; i < 20; i++ {
		wg.Go(func() { codes <- clockRequest(c, "p0", 1000).Code })
	}
	wg.Wait()
	close(codes)
	ok := 0
	for code := range codes {
		if code == 200 {
			ok++
		} else if code != 409 {
			t.Fatal(code)
		}
	}
	if ok != 1 {
		t.Fatal("duplicate accepted", ok)
	}
}

func TestProducerClockBindingNegatives(t *testing.T) {
	for _, name := range []string{"missing", "duplicate", "sent_mismatch", "foreign", "backward", "step", "marker_step", "receipt_wall", "receipt_before", "warmup_negative", "warmup_unsafe"} {
		t.Run(name, func(t *testing.T) {
			c, a, launch := clockFixture(t)
			receipt, warmup := time.Now(), time.Duration(0)
			switch name {
			case "missing":
				a.ClockProbes = nil
			case "duplicate":
				a.ClockProbes[1] = a.ClockProbes[0]
			case "sent_mismatch":
				a.ClockProbes[0].SentUnixMS++
			case "foreign":
				a.RunID = "foreign"
			case "backward":
				a.ObservedUnixMS = 1009
			case "step":
				c.probes["p2"] = clockExchange{sentMS: 1004, received: launch.Add(5 * time.Second), sending: launch.Add(5 * time.Second)}
			case "marker_step":
				a.ObservedUnixMS = 10000
			case "receipt_wall":
				receipt = receipt.Round(0)
			case "receipt_before":
				receipt = launch.Add(-time.Second)
			case "warmup_negative":
				warmup = -time.Second
			case "warmup_unsafe":
				warmup = time.Duration(1<<63 - 1)
			}
			if _, err := c.Bind(a, receipt, warmup); err == nil {
				t.Fatal("invalid binding accepted")
			}
		})
	}
	for _, when := range []time.Time{{}, time.Now().Round(0), time.Now().Add(time.Hour)} {
		if _, err := NewProducerClock("synthetic_test_fixture", when); err == nil {
			t.Fatal("invalid launch clock")
		}
	}
}

func TestProducerClockConcurrentBinding(t *testing.T) {
	c, a, _ := clockFixture(t)
	receipt := time.Now()
	var wg sync.WaitGroup
	errs := make(chan error, 20)
	for i := 0; i < 20; i++ {
		wg.Go(func() { _, err := c.Bind(a, receipt, 0); errs <- err })
	}
	wg.Wait()
	close(errs)
	ok := 0
	for err := range errs {
		if err == nil {
			ok++
		}
	}
	if ok != 1 {
		t.Fatal("binding reservation not exclusive", ok)
	}
}

func TestDecodeProducerAnchor(t *testing.T) {
	_, a, _ := clockFixture(t)
	raw, _ := json.Marshal(a)
	if _, err := DecodeProducerAnchor(raw); err != nil {
		t.Fatal(err)
	}
	for _, bad := range [][]byte{bytes.Replace(raw, []byte(`"iteration_index":0`), []byte(`"iteration_index":1`), 1), append(raw, raw...), bytes.Replace(raw, []byte(`"scenario":"work"`), []byte(`"scenario":null`), 1), bytes.Replace(raw, []byte(`"schema_version":1`), []byte(`"schema_version":1,"schema_version":1`), 1), []byte{0xff}, bytes.Repeat([]byte(" "), 4097)} {
		if _, err := DecodeProducerAnchor(bad); err == nil {
			t.Fatal("invalid anchor JSON accepted", string(bad))
		}
	}
}
