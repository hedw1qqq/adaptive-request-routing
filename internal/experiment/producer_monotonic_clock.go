package experiment

import (
	"encoding/json"
	"fmt"
	"io"
	"mime"
	"net/http"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const monotonicProducerSource = "k6_go_monotonic_spike_v1"
const maxProducerNS int64 = 1<<53 - 1

type MonotonicProducerProbe struct {
	ProbeID          string `json:"probe_id"`
	SentSourceNS     int64  `json:"sent_source_ns"`
	ReceivedSourceNS int64  `json:"received_source_ns"`
}

// MonotonicProducerAnchor is a distinct bound-source DTO. Direct source anchors
// and legacy Unix-ms anchors must not be silently reinterpreted as this type.
type MonotonicProducerAnchor struct {
	SchemaVersion   int                      `json:"schema_version"`
	ProtocolVersion int                      `json:"protocol_version"`
	Kind            string                   `json:"kind"`
	RunID           string                   `json:"run_id"`
	Scenario        string                   `json:"scenario"`
	IterationIndex  int64                    `json:"iteration_index"`
	ClockSource     string                   `json:"clock_source"`
	ClockModule     string                   `json:"clock_module"`
	GoVersion       string                   `json:"go_version"`
	EpochID         string                   `json:"epoch_id"`
	ScenarioStartNS int64                    `json:"scenario_start_ns"`
	ObservedNS      int64                    `json:"observed_ns"`
	ClockProbes     []MonotonicProducerProbe `json:"clock_probes"`
}

func (a MonotonicProducerAnchor) Validate() error {
	raw, err := json.Marshal(a)
	if err != nil {
		return ErrProducerClock
	}
	v, err := strictJSON(raw)
	if err != nil || schemas.Validate("producer-monotonic-bound-anchor", v) != nil || !validControlID(a.RunID) || a.ObservedNS < a.ScenarioStartNS {
		return ErrProducerClock
	}
	var previous int64
	for i, p := range a.ClockProbes {
		if p.ProbeID != fmt.Sprintf("p%d", i) || p.SentSourceNS < previous || p.ReceivedSourceNS < p.SentSourceNS || p.ReceivedSourceNS > a.ScenarioStartNS {
			return ErrProducerClock
		}
		previous = p.ReceivedSourceNS
	}
	return nil
}

func DecodeMonotonicProducerAnchor(raw []byte) (MonotonicProducerAnchor, error) {
	var a MonotonicProducerAnchor
	if len(raw) == 0 || len(raw) > maxClockBytes || !utf8.Valid(raw) {
		return a, ErrProducerClock
	}
	v, err := strictJSON(raw)
	if err != nil || schemas.Validate("producer-monotonic-bound-anchor", v) != nil {
		return a, ErrProducerClock
	}
	if json.Unmarshal(raw, &a) != nil {
		return a, ErrProducerClock
	}
	return a, a.Validate()
}

func NewMonotonicProducerClock(runID string, launch time.Time) (*ProducerClock, error) {
	c, err := NewProducerClock(runID, launch)
	if err != nil {
		return nil, err
	}
	c.monotonicSource = true
	return c, nil
}

func (c *ProducerClock) serveMonotonic(w http.ResponseWriter, r *http.Request) {
	received := c.now()
	if r.URL.Path != "/clock/v1/monotonic-probe" || r.URL.RawQuery != "" || r.URL.ForceQuery {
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
	if err != nil || schemas.Validate("producer-monotonic-probe", v) != nil {
		http.Error(w, "invalid clock request", 400)
		return
	}
	m := v.(map[string]any)
	id, epoch := m["probe_id"].(string), m["epoch_id"].(string)
	sent, err := m["sent_source_ns"].(json.Number).Int64()
	if err != nil || m["run_id"] != c.runID {
		http.Error(w, "invalid clock request", 400)
		return
	}
	c.mu.Lock()
	if c.bound {
		c.mu.Unlock()
		http.Error(w, "clock binding closed", 409)
		return
	}
	if id != fmt.Sprintf("p%d", len(c.probes)) || (c.epoch != "" && c.epoch != epoch) {
		c.mu.Unlock()
		http.Error(w, "clock replay/order/epoch mismatch", 409)
		return
	}
	sending := c.now()
	valid := monotonic(received) && monotonic(sending) && !received.Before(c.launch) && !sending.Before(received) && int64(sending.Sub(c.launch)) <= maxProducerNS
	if previous, ok := c.probes[fmt.Sprintf("p%d", len(c.probes)-1)]; ok {
		valid = valid && sent >= previous.sentNS && !received.Before(previous.sending)
	}
	if !valid {
		c.mu.Unlock()
		http.Error(w, "invalid host/source clock", 500)
		return
	}
	c.epoch = epoch
	c.probes[id] = clockExchange{sentNS: sent, received: received, sending: sending}
	c.mu.Unlock()
	m["acknowledged"] = true
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(m)
}

type MonotonicHostClockProbe struct {
	ProbeID          string `json:"probe_id"`
	SentSourceNS     int64  `json:"sent_source_ns"`
	ReceivedOffsetNS int64  `json:"received_offset_ns"`
	SendingOffsetNS  int64  `json:"sending_offset_ns"`
}

type MonotonicProducerBinding struct {
	SchemaVersion                 int                       `json:"schema_version"`
	ProtocolVersion               int                       `json:"protocol_version"`
	Kind                          string                    `json:"kind"`
	Producer                      MonotonicProducerAnchor   `json:"producer"`
	HostProbes                    []MonotonicHostClockProbe `json:"host_probes"`
	HostLaunchUTC                 string                    `json:"host_launch_utc"`
	HostReceiptUTC                string                    `json:"host_receipt_utc"`
	HostReceiptOffsetNS           int64                     `json:"host_receipt_offset_ns"`
	EstimatedScenarioOriginUTC    string                    `json:"estimated_scenario_origin_utc"`
	EstimatedMeasurementOriginUTC string                    `json:"estimated_measurement_origin_utc"`
	WarmupNS                      int64                     `json:"warmup_ns"`
	ConditionalLowerNS            int64                     `json:"conditional_lower_ns"`
	ConditionalUpperNS            int64                     `json:"conditional_upper_ns"`
	ConditionalIntervalWidthNS    int64                     `json:"conditional_interval_width_ns"`
	ClockErrorBoundNS             *int64                    `json:"clock_error_bound_ns"`
	H1Eligible                    bool                      `json:"h1_eligible"`
	H2Eligible                    bool                      `json:"h2_eligible"`
	Anchor                        TimeAnchor                `json:"-"`
}

// BindMonotonic computes only the conditional offset interval of ADR0052.
// A monotonic source does not establish an absolute rate/drift/error bound.
func (c *ProducerClock) BindMonotonic(a MonotonicProducerAnchor, receipt time.Time, warmup time.Duration) (MonotonicProducerBinding, error) {
	if !c.monotonicSource || a.Validate() != nil || a.RunID != c.runID || !monotonic(receipt) || receipt.Before(c.launch) || receipt.After(c.now()) || warmup < 0 || int64(warmup) > maxProducerNS || receipt.Sub(c.launch) > time.Duration(maxProducerNS)-warmup {
		return MonotonicProducerBinding{}, ErrProducerClock
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.bound || len(c.probes) != 3 || c.epoch != a.EpochID {
		return MonotonicProducerBinding{}, ErrProducerClock
	}
	receiptNS := int64(receipt.Sub(c.launch))
	lower, upper := int64(0), receiptNS-(a.ObservedNS-a.ScenarioStartNS)
	host := make([]MonotonicHostClockProbe, 0, 3)
	for _, p := range a.ClockProbes {
		x, ok := c.probes[p.ProbeID]
		if !ok || x.sentNS != p.SentSourceNS || x.sending.After(receipt) {
			return MonotonicProducerBinding{}, ErrProducerClock
		}
		h2, h3 := int64(x.received.Sub(c.launch)), int64(x.sending.Sub(c.launch))
		l, u := h3+a.ScenarioStartNS-p.ReceivedSourceNS, h2+a.ScenarioStartNS-p.SentSourceNS
		if l > lower {
			lower = l
		}
		if u < upper {
			upper = u
		}
		host = append(host, MonotonicHostClockProbe{p.ProbeID, p.SentSourceNS, h2, h3})
	}
	if lower > upper {
		return MonotonicProducerBinding{}, ErrProducerClock
	}
	origin := c.launch.Add(time.Duration(lower + (upper-lower)/2))
	a.ClockProbes = append([]MonotonicProducerProbe(nil), a.ClockProbes...)
	c.bound = true
	return MonotonicProducerBinding{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_monotonic_clock_binding", Producer: a, HostProbes: host,
		HostLaunchUTC: c.launch.UTC().Format(time.RFC3339Nano), HostReceiptUTC: receipt.UTC().Format(time.RFC3339Nano), HostReceiptOffsetNS: receiptNS,
		EstimatedScenarioOriginUTC: origin.UTC().Format(time.RFC3339Nano), EstimatedMeasurementOriginUTC: origin.Add(warmup).UTC().Format(time.RFC3339Nano), WarmupNS: int64(warmup),
		ConditionalLowerNS: lower, ConditionalUpperNS: upper, ConditionalIntervalWidthNS: upper - lower, Anchor: TimeAnchor{Origin: origin.Add(warmup)}}, nil
}
