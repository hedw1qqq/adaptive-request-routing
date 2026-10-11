package experiment

import (
	"encoding/json"
	"errors"
	"math"
	"strconv"
	"strings"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

// MarshalJSON emits only the selected policy's keys, including explicit zeros.
// omitempty cannot preserve no_age/no_explore or plain Peak beta=0 contracts.
func (c Config) MarshalJSON() ([]byte, error) {
	type alias Config
	p := c.Policy
	values := map[string]float64{}
	switch c.Algorithm {
	case routing.P2CEWMA:
		values = map[string]float64{"tau_ms": p.TauMS, "prior_ms": p.PriorMS, "min_ms": p.MinMS, "epsilon": p.Epsilon}
	case routing.P2CPeakEWMA:
		values = map[string]float64{"tau_ms": p.TauMS, "epsilon": p.Epsilon, "beta": p.Beta}
	case routing.P2CDAE:
		values = map[string]float64{"tau_fast_ms": p.TauFastMS, "tau_slow_ms": p.TauSlowMS, "prior_ms": p.PriorMS, "min_ms": p.MinMS, "epsilon": p.Epsilon, "beta": p.Beta}
	}
	return json.Marshal(struct {
		*alias
		Policy map[string]float64 `json:"policy"`
	}{(*alias)(&c), values})
}

func validateTypedConfigSchema(c Config) error {
	b, err := json.Marshal(c)
	if err != nil {
		return err
	}
	v, err := strictJSON(b)
	if err != nil {
		return err
	}
	return schemas.Validate("config", v)
}

type LoadStage struct {
	DurationMS    int64 `json:"duration_ms"`
	TargetRateRPS int   `json:"target_rate_rps"`
}
type LoadPlan struct {
	SchemaVersion    int         `json:"schema_version"`
	ProtocolVersion  int         `json:"protocol_version"`
	RunID            string      `json:"run_id"`
	Endpoint         string      `json:"endpoint"`
	WorkloadSeed     string      `json:"workload_seed"`
	Profile          string      `json:"profile"`
	ResponseBytes    int         `json:"response_bytes"`
	LongFraction     float64     `json:"long_fraction"`
	IndexOffset      int64       `json:"index_offset"`
	StartRateRPS     int         `json:"start_rate_rps"`
	Stages           []LoadStage `json:"stages"`
	PreallocatedVUs  int         `json:"preallocated_vus"`
	MaxVUs           int         `json:"max_vus"`
	ClientDeadlineMS int64       `json:"client_deadline_ms"`
	GracefulStopMS   int64       `json:"graceful_stop_ms"`
}
type ResolveOptions struct {
	RunID, Endpoint             string
	WarmupSeconds, DrainSeconds int
}
type LoadResolution struct {
	SchemaVersion            int      `json:"schema_version"`
	ProtocolVersion          int      `json:"protocol_version"`
	Kind                     string   `json:"kind"`
	ResearchResults          bool     `json:"research_results"`
	Config                   Config   `json:"config"`
	LoadPlan                 LoadPlan `json:"load_plan"`
	MeasurementStartOffsetMS int64    `json:"measurement_start_offset_ms"`
	MeasurementEndOffsetMS   int64    `json:"measurement_end_offset_ms"`
}

func (LoadResolution) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "kind", "research_results", "config", "load_plan", "measurement_start_offset_ms", "measurement_end_offset_ms"}
}

// ResolveLoad is a pure conversion. It validates parameters, but does not
// attest calibration, preregistration, host isolation or actual runtime t0.
func ResolveLoad(c Config, o ResolveOptions) (LoadResolution, error) {
	if err := c.Validate(); err != nil {
		return LoadResolution{}, err
	}
	if strings.TrimSpace(o.RunID) == "" || utf8.RuneCountInString(o.RunID) > 64 || o.WarmupSeconds < 0 || o.WarmupSeconds > 86400 || o.DrainSeconds <= 0 || o.DrainSeconds > 600 || o.DrainSeconds*1000 < int(c.Deadlines.ClientMS) {
		return LoadResolution{}, errors.New("invalid resolution identity/phases")
	}
	p := LoadPlan{SchemaVersion: 1, ProtocolVersion: 2, RunID: o.RunID, Endpoint: o.Endpoint, WorkloadSeed: strconv.FormatUint(c.Seeds.Workload, 10), Profile: c.Workload.Profile, ResponseBytes: c.Workload.ResponseBytes, LongFraction: c.Workload.LongFraction, StartRateRPS: *c.Arrivals.StartRateRPS, PreallocatedVUs: c.Arrivals.PreallocatedVUs, MaxVUs: c.Arrivals.MaxVUs, ClientDeadlineMS: int64(c.Deadlines.ClientMS), GracefulStopMS: int64(o.DrainSeconds) * 1000, Stages: []LoadStage{}}
	rate := p.StartRateRPS
	area := 0.
	if o.WarmupSeconds > 0 {
		connectionRate := math.Round(.3 * c.Arrivals.ReferenceCapacityRPS)
		if connectionRate < 1 || connectionRate > 1e9 {
			return LoadResolution{}, errors.New("connection warmup rate outside k6 integer range")
		}
		connectionSeconds := min(30, o.WarmupSeconds)
		p.StartRateRPS = int(connectionRate)
		p.Stages = append(p.Stages, LoadStage{int64(connectionSeconds) * 1000, p.StartRateRPS})
		area = float64(connectionSeconds) * connectionRate
		if p.StartRateRPS != rate {
			p.Stages = append(p.Stages, LoadStage{0, rate})
		}
		if remaining := o.WarmupSeconds - connectionSeconds; remaining > 0 {
			p.Stages = append(p.Stages, LoadStage{int64(remaining) * 1000, rate})
			area += float64(remaining) * float64(rate)
		}
	}
	total := int64(o.WarmupSeconds) * 1000
	for _, s := range c.Arrivals.Stages {
		if s.Transition == "hold" && s.RateRPS != rate {
			p.Stages = append(p.Stages, LoadStage{0, s.RateRPS})
			rate = s.RateRPS
		}
		ms := int64(s.DurationS * 1000)
		area += (float64(rate) + float64(s.RateRPS)) * .5 * float64(ms) / 1000
		// These are also the limits used by the pinned JS generator validator.
		if ms > 9007199254-total {
			return LoadResolution{}, errors.New("unsafe load duration extent")
		}
		total += ms
		p.Stages = append(p.Stages, LoadStage{ms, s.RateRPS})
		rate = s.RateRPS
	}
	if area < 1 || math.IsInf(area, 0) || math.Floor(area)+1 > 9007199254740991 || total+p.GracefulStopMS > 9007199254 {
		return LoadResolution{}, errors.New("unsafe iteration or duration extent")
	}
	b, err := json.Marshal(p)
	if err != nil {
		return LoadResolution{}, err
	}
	v, err := strictJSON(b)
	if err != nil {
		return LoadResolution{}, err
	}
	if err := schemas.Validate("load-plan", v); err != nil {
		return LoadResolution{}, err
	}
	return LoadResolution{SchemaVersion: 1, ProtocolVersion: 2, Kind: "protocol2_load_resolution", Config: c, LoadPlan: p, MeasurementStartOffsetMS: int64(o.WarmupSeconds) * 1000, MeasurementEndOffsetMS: total}, nil
}
