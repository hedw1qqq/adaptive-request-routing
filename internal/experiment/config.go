package experiment

import (
	"errors"
	"fmt"
	"math"
	"net/url"
	"strings"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type Config struct {
	SchemaVersion   int                `json:"schema_version"`
	ProtocolVersion int                `json:"protocol_version"`
	ExperimentID    string             `json:"experiment_id"`
	Scenario        string             `json:"scenario"`
	Algorithm       routing.PolicyID   `json:"algorithm"`
	Variant         routing.Variant    `json:"variant"`
	Seeds           Seeds              `json:"seeds"`
	Replicas        ReplicasConfig     `json:"replicas"`
	Workload        WorkloadConfig     `json:"workload"`
	Arrivals        ArrivalsConfig     `json:"arrivals"`
	Deadlines       DeadlinesConfig    `json:"deadlines"`
	Router          RouterConfig       `json:"router"`
	Health          HealthConfig       `json:"health"`
	Policy          PolicyConfig       `json:"policy"`
	Observations    ObservationsConfig `json:"observations"`
	Resources       ResourcesConfig    `json:"resources"`
	InitialStates   []InitialState     `json:"initial_states"`
	Events          []ConfigEvent      `json:"events"`
}
type ReplicaEndpoint struct {
	ID  string `json:"id"`
	URL string `json:"url"`
}
type ReplicasConfig struct {
	Count         int               `json:"count"`
	Workers       int               `json:"workers"`
	QueueCapacity int               `json:"queue_capacity"`
	Endpoints     []ReplicaEndpoint `json:"endpoints"`
}
type WorkloadConfig struct {
	Profile       string  `json:"profile"`
	Distribution  string  `json:"distribution"`
	MeanServiceMS float64 `json:"mean_service_ms"`
	ResponseBytes int     `json:"response_bytes"`
	LongFraction  float64 `json:"long_fraction"`
	ShortMS       float64 `json:"short_ms"`
	LongMS        float64 `json:"long_ms"`
	CPUIterations uint64  `json:"cpu_iterations"`
}
type ArrivalStage struct {
	DurationS  float64 `json:"duration_s"`
	RateRPS    int     `json:"rate_rps"`
	Transition string  `json:"transition"`
}
type ArrivalsConfig struct {
	ReferenceCapacityRPS float64        `json:"reference_capacity_rps"`
	StartRateRPS         *int           `json:"start_rate_rps"`
	Stages               []ArrivalStage `json:"stages"`
	PreallocatedVUs      int            `json:"preallocated_vus"`
	MaxVUs               int            `json:"max_vus"`
}
type DeadlinesConfig struct {
	RouterMS float64 `json:"router_ms"`
	ClientMS float64 `json:"client_ms"`
	DialMS   float64 `json:"dial_ms"`
}
type RouterConfig struct {
	MaxInflight       int `json:"max_inflight"`
	RequestLimitBytes int `json:"request_limit_bytes"`
}
type HealthConfig struct {
	ProbeIntervalMS float64 `json:"probe_interval_ms"`
	ProbeTimeoutMS  float64 `json:"probe_timeout_ms"`
	Failures        int     `json:"failures"`
	Successes       int     `json:"successes"`
	CooldownMS      float64 `json:"cooldown_ms"`
}
type PolicyConfig struct {
	TauMS     float64 `json:"tau_ms,omitempty"`
	PriorMS   float64 `json:"prior_ms,omitempty"`
	MinMS     float64 `json:"min_ms,omitempty"`
	Epsilon   float64 `json:"epsilon,omitempty"`
	Beta      float64 `json:"beta,omitempty"`
	TauFastMS float64 `json:"tau_fast_ms,omitempty"`
	TauSlowMS float64 `json:"tau_slow_ms,omitempty"`
}
type ObservationsConfig struct {
	SLOMS             float64 `json:"slo_ms"`
	ScrapeIntervalMS  float64 `json:"scrape_interval_ms"`
	WindowS           float64 `json:"window_s"`
	AdaptationWindowS float64 `json:"adaptation_window_s"`
	PairTraceFraction float64 `json:"pair_trace_fraction"`
	Seed              uint64  `json:"seed"`
	RawBufferCapacity int     `json:"raw_buffer_capacity"`
}
type ResourceConfig struct {
	CPUs       string `json:"cpus"`
	MemoryMB   int    `json:"memory_mb"`
	GOMAXPROCS int    `json:"gomaxprocs"`
}
type ResourcesConfig struct {
	Router    ResourceConfig `json:"router"`
	Replica   ResourceConfig `json:"replica"`
	Generator ResourceConfig `json:"generator"`
}
type FaultState struct {
	ServiceMultiplier float64 `json:"service_multiplier"`
	Available         bool    `json:"available"`
	FailProbability   float64 `json:"fail_probability"`
}
type InitialState struct {
	ReplicaID string     `json:"replica_id"`
	State     FaultState `json:"state"`
}
type ConfigEvent struct {
	OffsetS    float64     `json:"offset_s"`
	EventID    string      `json:"event_id"`
	ReplicaIDs []string    `json:"replica_ids"`
	Type       string      `json:"type"`
	State      *FaultState `json:"state"`
}

func duration(value float64, unit time.Duration) (time.Duration, error) {
	n := value * float64(unit)
	if math.IsNaN(n) || math.IsInf(n, 0) || n <= 0 || n >= float64(math.MaxInt64) || math.Abs(n-math.Round(n)) > 1e-6 {
		return 0, errors.New("duration cannot be represented in nanoseconds")
	}
	return time.Duration(math.Round(n)), nil
}

func (c Config) RoutingConfig() (routing.Config, error) {
	r := routing.Config{PolicyID: c.Algorithm, Variant: c.Variant, MaxInflight: c.Router.MaxInflight}
	penalty, err := duration(c.Deadlines.RouterMS, time.Millisecond)
	if err != nil {
		return r, err
	}
	r.FeedbackPenalty = penalty
	p := c.Policy
	unused := p
	switch c.Algorithm {
	case routing.P2CEWMA:
		unused.TauMS, unused.PriorMS, unused.MinMS, unused.Epsilon = 0, 0, 0, 0
	case routing.P2CPeakEWMA:
		unused.TauMS, unused.Epsilon, unused.Beta = 0, 0, 0
	case routing.P2CDAE:
		unused.TauFastMS, unused.TauSlowMS, unused.PriorMS, unused.MinMS, unused.Epsilon, unused.Beta = 0, 0, 0, 0, 0, 0
	}
	if unused != (PolicyConfig{}) {
		return r, errors.New("irrelevant policy parameters")
	}
	get := func(v float64) time.Duration {
		d, e := duration(v, time.Millisecond)
		if e != nil && err == nil {
			err = e
		}
		return d
	}
	switch c.Algorithm {
	case routing.P2CEWMA:
		r.EWMA = &routing.EWMAConfig{Tau: get(p.TauMS), Prior: get(p.PriorMS), Min: get(p.MinMS), Epsilon: p.Epsilon}
	case routing.P2CPeakEWMA:
		r.Peak = &routing.PeakConfig{Tau: get(p.TauMS), Epsilon: p.Epsilon, Beta: p.Beta}
	case routing.P2CDAE:
		r.DAE = &routing.DAEConfig{TauFast: get(p.TauFastMS), TauSlow: get(p.TauSlowMS), Prior: get(p.PriorMS), Min: get(p.MinMS), Epsilon: p.Epsilon, Beta: p.Beta}
	}
	if err != nil {
		return r, err
	}
	return r, r.Validate()
}
func (c Config) ReplicaWorkload() (replica.Workload, error) {
	p := c.Workload
	var err error
	get := func(v float64) time.Duration {
		d, e := duration(v, time.Millisecond)
		if e != nil && err == nil {
			err = e
		}
		return d
	}
	w := replica.Workload{Profile: p.Profile, Distribution: p.Distribution, Mean: get(p.MeanServiceMS), Short: get(p.ShortMS), Long: get(p.LongMS), LongFraction: p.LongFraction, ResponseBytes: p.ResponseBytes, CPUIterations: p.CPUIterations, Seed: c.Seeds.Workload}
	if err != nil {
		return w, err
	}
	return w, w.Validate()
}

// Validate also serves typed callers; schema validation prevents unknown or
// missing wire fields in DecodeConfig. This method never sets defaults.
func (c Config) Validate() error {
	if err := validateTypedConfigSchema(c); err != nil {
		return err
	}
	if strings.TrimSpace(c.ExperimentID) == "" {
		return errors.New("empty experiment ID")
	}
	if _, err := c.RoutingConfig(); err != nil {
		return fmt.Errorf("policy: %w", err)
	}
	w, err := c.ReplicaWorkload()
	if err != nil {
		return fmt.Errorf("workload: %w", err)
	}
	ids, urls := map[string]bool{}, map[string]bool{}
	if c.Replicas.Count != len(c.Replicas.Endpoints) {
		return errors.New("endpoint count mismatch")
	}
	if len(c.InitialStates) != len(c.Replicas.Endpoints) {
		return errors.New("initial state count mismatch")
	}
	for i, s := range c.InitialStates {
		if s.ReplicaID != c.Replicas.Endpoints[i].ID {
			return errors.New("initial states must match endpoint order")
		}
		if err := w.CheckMultiplier(s.State.ServiceMultiplier); err != nil {
			return err
		}
	}
	for _, e := range c.Replicas.Endpoints {
		u, err := url.Parse(e.URL)
		if err != nil || u.Scheme != "http" || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || (u.Path != "" && u.Path != "/") || strings.TrimSpace(e.ID) == "" || ids[e.ID] || urls[e.URL] {
			return errors.New("invalid or duplicate replica endpoint")
		}
		ids[e.ID] = true
		urls[e.URL] = true
	}
	if c.Arrivals.PreallocatedVUs != c.Arrivals.MaxVUs {
		return errors.New("VU allocation must be fixed")
	}
	if c.Deadlines.DialMS > c.Deadlines.RouterMS || c.Deadlines.RouterMS >= c.Deadlines.ClientMS {
		return errors.New("deadline ordering")
	}
	if c.Health.ProbeTimeoutMS >= c.Health.ProbeIntervalMS {
		return errors.New("probe timeout ordering")
	}
	for _, v := range []float64{c.Deadlines.RouterMS, c.Deadlines.ClientMS, c.Deadlines.DialMS, c.Health.ProbeIntervalMS, c.Health.ProbeTimeoutMS, c.Health.CooldownMS, c.Observations.SLOMS, c.Observations.ScrapeIntervalMS} {
		if _, err := duration(v, time.Millisecond); err != nil {
			return err
		}
	}
	for _, v := range []float64{c.Observations.WindowS, c.Observations.AdaptationWindowS} {
		if _, err := duration(v, time.Second); err != nil {
			return err
		}
	}
	if math.Trunc(c.Deadlines.ClientMS) != c.Deadlines.ClientMS || c.Deadlines.ClientMS > 600000 {
		return errors.New("client deadline must be whole milliseconds <=600000")
	}
	var total float64
	for _, s := range c.Arrivals.Stages {
		if s.Transition != "hold" && s.Transition != "ramp" {
			return errors.New("explicit stage transition required")
		}
		if s.DurationS*1000 != math.Trunc(s.DurationS*1000) {
			return errors.New("stage requires whole milliseconds")
		}
		if _, err := duration(s.DurationS, time.Second); err != nil {
			return err
		}
		total += s.DurationS
	}
	if c.Arrivals.StartRateRPS == nil {
		return errors.New("explicit initial rate required")
	}
	previous := -1.
	eventIDs := map[string]bool{}
	for _, e := range c.Events {
		if e.OffsetS <= previous || e.OffsetS >= total || strings.TrimSpace(e.EventID) == "" || eventIDs[e.EventID] {
			return errors.New("invalid event time or duplicate ID")
		}
		if e.OffsetS*1000 != math.Trunc(e.OffsetS*1000) {
			return errors.New("event offset requires whole milliseconds")
		}
		targets := map[string]bool{}
		for _, id := range e.ReplicaIDs {
			if !ids[id] || targets[id] {
				return errors.New("invalid event target")
			}
			targets[id] = true
		}
		if (e.Type == "state") != (e.State != nil) {
			return errors.New("event state/type mismatch")
		}
		if e.State != nil {
			if err := w.CheckMultiplier(e.State.ServiceMultiplier); err != nil {
				return err
			}
		}
		previous = e.OffsetS
		eventIDs[e.EventID] = true
	}
	return nil
}
