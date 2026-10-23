package experiment

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const maxClockBytes = 4096
const maxClockMS int64 = 9007199254 // Differences converted to ns must remain JS safe.

var ErrProducerClock = errors.New("producer clock alignment failed")

type ProducerProbe struct {
	ProbeID        string `json:"probe_id"`
	SentUnixMS     int64  `json:"sent_unix_ms"`
	ReceivedUnixMS int64  `json:"received_unix_ms"`
}

type ProducerAnchor struct {
	SchemaVersion       int             `json:"schema_version"`
	ProtocolVersion     int             `json:"protocol_version"`
	Kind                string          `json:"kind"`
	RunID               string          `json:"run_id"`
	Scenario            string          `json:"scenario"`
	IterationIndex      int64           `json:"iteration_index"`
	ScenarioStartUnixMS int64           `json:"scenario_start_unix_ms"`
	ObservedUnixMS      int64           `json:"observed_unix_ms"`
	ClockProbes         []ProducerProbe `json:"clock_probes"`
}

func (a ProducerAnchor) Validate() error {
	const maxInteger int64 = 9007199254740991
	if a.SchemaVersion != 1 || a.ProtocolVersion != 2 || a.Kind != "producer_anchor" || !validControlID(a.RunID) || a.Scenario != "work" || a.IterationIndex != 0 || a.ScenarioStartUnixMS < 0 || a.ObservedUnixMS < a.ScenarioStartUnixMS || a.ObservedUnixMS > maxInteger || a.ObservedUnixMS-a.ScenarioStartUnixMS > maxClockMS || a.ClockProbes == nil || len(a.ClockProbes) != 0 && len(a.ClockProbes) != 3 {
		return ErrProducerClock
	}
	var previous int64
	for i, p := range a.ClockProbes {
		if p.ProbeID != fmt.Sprintf("p%d", i) || p.SentUnixMS < previous || p.ReceivedUnixMS < p.SentUnixMS || p.ReceivedUnixMS > a.ScenarioStartUnixMS || a.ObservedUnixMS-p.SentUnixMS > maxClockMS {
			return ErrProducerClock
		}
		previous = p.ReceivedUnixMS
	}
	return nil
}

func DecodeProducerAnchor(raw []byte) (ProducerAnchor, error) {
	if len(raw) == 0 || len(raw) > maxClockBytes || !utf8.Valid(raw) {
		return ProducerAnchor{}, ErrProducerClock
	}
	v, err := strictJSON(raw)
	if err != nil {
		return ProducerAnchor{}, ErrProducerClock
	}
	if err := schemas.Validate("producer-anchor", v); err != nil {
		return ProducerAnchor{}, ErrProducerClock
	}
	var a ProducerAnchor
	if err := json.Unmarshal(raw, &a); err != nil {
		return a, ErrProducerClock
	}
	return a, a.Validate()
}

type clockExchange struct {
	sentMS            int64
	sentNS            int64
	received, sending time.Time
}

// ProducerClock owns only a bounded probe ledger. The runner owns the private
// listener, its network access/timeouts, generator lifecycle and stdout reader.
type ProducerClock struct {
	mu              sync.Mutex
	runID           string
	launch          time.Time
	probes          map[string]clockExchange
	bound           bool
	now             func() time.Time
	monotonicSource bool
	epoch           string
}

func monotonic(t time.Time) bool { return !t.IsZero() && t != t.Round(0) }

func NewProducerClock(runID string, launch time.Time) (*ProducerClock, error) {
	if !validControlID(runID) || !monotonic(launch) || launch.After(time.Now()) {
		return nil, ErrProducerClock
	}
	return &ProducerClock{runID: runID, launch: launch, probes: make(map[string]clockExchange, 3), now: time.Now}, nil
}

func (c *ProducerClock) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if c.monotonicSource {
		c.serveMonotonic(w, r)
		return
	}
	received := c.now()
	if r.URL.Path != "/clock/v1/probe" || r.URL.RawQuery != "" || r.URL.ForceQuery {
		http.Error(w, "unknown clock path", 404)
		return
	}
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", "POST")
		http.Error(w, "POST required", 405)
		return
	}
	mt, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || mt != "application/json" {
		http.Error(w, "JSON required", 415)
		return
	}
	// Limit both declared and streamed bodies; caller configures read timeouts.
	if r.ContentLength > maxClockBytes {
		http.Error(w, "invalid clock request", 400)
		return
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, maxClockBytes+1))
	if err != nil || len(raw) > maxClockBytes || !utf8.Valid(raw) {
		http.Error(w, "invalid clock request", 400)
		return
	}
	v, err := strictJSON(raw)
	m, ok := v.(map[string]any)
	if err != nil || !ok || len(m) != 5 {
		http.Error(w, "invalid clock request", 400)
		return
	}
	// Explicit scalar/key checks avoid case-insensitive struct decoding and null
	// coercion. Exactly five keys and all five named values must match.
	probe, ok := m["probe_id"].(string)
	sent, numberOK := m["sent_unix_ms"].(json.Number)
	ms, numberErr := sent.Int64()
	if !numberOK || numberErr != nil || ms < 0 || ms > 9007199254740991 || m["run_id"] != c.runID || m["schema_version"] != json.Number("1") || m["protocol_version"] != json.Number("2") || !ok || probe != "p0" && probe != "p1" && probe != "p2" {
		http.Error(w, "invalid clock request", 400)
		return
	}
	c.mu.Lock()
	if c.bound {
		c.mu.Unlock()
		http.Error(w, "clock binding closed", 409)
		return
	}
	if _, exists := c.probes[probe]; exists {
		c.mu.Unlock()
		http.Error(w, "probe replay", 409)
		return
	}
	sending := c.now()
	if !monotonic(received) || !monotonic(sending) || received.Before(c.launch) || sending.Before(received) {
		c.mu.Unlock()
		http.Error(w, "invalid host clock", 500)
		return
	}
	c.probes[probe] = clockExchange{sentMS: ms, received: received, sending: sending}
	c.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	// h3 precedes response bytes. Lost ACK is not retried by the producer.
	_ = json.NewEncoder(w).Encode(struct {
		SchemaVersion   int    `json:"schema_version"`
		ProtocolVersion int    `json:"protocol_version"`
		RunID           string `json:"run_id"`
		ProbeID         string `json:"probe_id"`
		SentUnixMS      int64  `json:"sent_unix_ms"`
		Acknowledged    bool   `json:"acknowledged"`
	}{1, 2, c.runID, probe, ms, true})
}

// ProducerBinding contains a CONDITIONAL causal interval; unknown drift/error
// means it cannot certify H1. Anchor has a monotonic component only in memory.
type ProducerBinding struct {
	SchemaVersion                 int              `json:"schema_version"`
	ProtocolVersion               int              `json:"protocol_version"`
	Kind                          string           `json:"kind"`
	Producer                      ProducerAnchor   `json:"producer"`
	HostProbes                    []HostClockProbe `json:"host_probes"`
	HostLaunchUTC                 string           `json:"host_launch_utc"`
	HostReceiptUTC                string           `json:"host_receipt_utc"`
	HostReceiptOffsetNS           int64            `json:"host_receipt_offset_ns"`
	EstimatedScenarioOriginUTC    string           `json:"estimated_scenario_origin_utc"`
	EstimatedMeasurementOriginUTC string           `json:"estimated_measurement_origin_utc"`
	WarmupNS                      int64            `json:"warmup_ns"`
	ConditionalLowerNS            int64            `json:"conditional_lower_ns"`
	ConditionalUpperNS            int64            `json:"conditional_upper_ns"`
	ConditionalIntervalWidthNS    int64            `json:"conditional_interval_width_ns"`
	ClockErrorBoundNS             *int64           `json:"clock_error_bound_ns"`
	H1Eligible                    bool             `json:"h1_eligible"`
	H2Eligible                    bool             `json:"h2_eligible"`
	Anchor                        TimeAnchor       `json:"-"`
}

type HostClockProbe struct {
	ProbeID          string `json:"probe_id"`
	SentUnixMS       int64  `json:"sent_unix_ms"`
	ReceivedOffsetNS int64  `json:"received_offset_ns"`
	SendingOffsetNS  int64  `json:"sending_offset_ns"`
}

// Bind rejects guessed clocks and only projects owned, one-time setup probes.
// It does not prove that a clock was step-free or bounded-drift during the run.
func (c *ProducerClock) Bind(a ProducerAnchor, receipt time.Time, warmup time.Duration) (ProducerBinding, error) {
	if c.monotonicSource || a.Validate() != nil || a.RunID != c.runID || len(a.ClockProbes) != 3 || !monotonic(receipt) || receipt.Before(c.launch) || receipt.After(c.now()) || warmup < 0 || int64(warmup) > 9007199254740991 || receipt.Sub(c.launch) > time.Duration(9007199254740991)-warmup {
		return ProducerBinding{}, ErrProducerClock
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.bound || len(c.probes) != 3 {
		return ProducerBinding{}, ErrProducerClock
	}
	lower, upper := c.launch, receipt
	// Receipt cannot precede the producer's marker observation under the same
	// conditional clock model. It still never becomes an exact scenario origin.
	if u := receipt.Add(2*time.Millisecond - time.Duration(a.ObservedUnixMS-a.ScenarioStartUnixMS)*time.Millisecond); u.Before(upper) {
		upper = u
	}
	hostProbes := make([]HostClockProbe, 0, 3)
	for _, p := range a.ClockProbes {
		x, ok := c.probes[p.ProbeID]
		if !ok || x.sentMS != p.SentUnixMS || x.sending.After(receipt) {
			return ProducerBinding{}, ErrProducerClock
		}
		hostProbes = append(hostProbes, HostClockProbe{p.ProbeID, x.sentMS, int64(x.received.Sub(c.launch)), int64(x.sending.Sub(c.launch))})
		l := x.sending.Add(time.Duration(a.ScenarioStartUnixMS-p.ReceivedUnixMS)*time.Millisecond - 2*time.Millisecond)
		u := x.received.Add(time.Duration(a.ScenarioStartUnixMS-p.SentUnixMS)*time.Millisecond + 2*time.Millisecond)
		if l.After(lower) {
			lower = l
		}
		if u.Before(upper) {
			upper = u
		}
	}
	if lower.After(upper) {
		return ProducerBinding{}, ErrProducerClock
	}
	origin := lower.Add(upper.Sub(lower) / 2)
	c.bound = true
	a.ClockProbes = append([]ProducerProbe(nil), a.ClockProbes...)
	return ProducerBinding{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_clock_binding", Producer: a, HostProbes: hostProbes,
		HostLaunchUTC: c.launch.UTC().Format(time.RFC3339Nano), HostReceiptUTC: receipt.UTC().Format(time.RFC3339Nano), HostReceiptOffsetNS: int64(receipt.Sub(c.launch)),
		EstimatedScenarioOriginUTC: origin.UTC().Format(time.RFC3339Nano), EstimatedMeasurementOriginUTC: origin.Add(warmup).UTC().Format(time.RFC3339Nano), WarmupNS: int64(warmup),
		ConditionalLowerNS: int64(lower.Sub(c.launch)), ConditionalUpperNS: int64(upper.Sub(c.launch)), ConditionalIntervalWidthNS: int64(upper.Sub(lower)), Anchor: TimeAnchor{Origin: origin.Add(warmup)}}, nil
}
