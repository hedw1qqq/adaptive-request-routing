// Package experiment plans protocol2 runs without executing workloads.
package experiment

import (
	"errors"
	"fmt"
	"hash/fnv"
	"math"
	"math/rand/v2"
	"sort"
	"strconv"
	"strings"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type PlanOptions struct {
	PrimaryBlocks, WarmupSeconds, DrainSeconds, CooldownSeconds int
	OrderSeed                                                   uint64
	E09Rates                                                    []float64
	Mode                                                        PlanMode
	Registration                                                *VerifiedRegistration
}
type PlanMode string

const (
	Budget     PlanMode = "budget"
	Registered PlanMode = "registered"
)

type Seeds struct {
	Workload uint64 `json:"workload"`
	Routing  uint64 `json:"routing"`
	Fault    uint64 `json:"fault"`
	Order    uint64 `json:"order"`
}
type Job struct {
	PlanKey            string           `json:"plan_key"`
	CellKey            string           `json:"cell_key"`
	Series             string           `json:"series"`
	Profile            string           `json:"profile"`
	Scenario           string           `json:"scenario"`
	E09Alpha           *float64         `json:"e09_alpha"`
	Algorithm          routing.PolicyID `json:"algorithm"`
	Variant            routing.Variant  `json:"variant"`
	Block              int              `json:"block"`
	MeasurementSeconds int              `json:"measurement_seconds"`
	Seeds              Seeds            `json:"seeds"`
	OrderStratum       string           `json:"order_stratum"`
	Position           int              `json:"position"`
}
type E10Budget struct {
	MicroSamples           int `json:"micro_samples"`
	FastRuns               int `json:"fast_runs"`
	FastMeasurementSeconds int `json:"fast_measurement_seconds"`
}
type ReproductionBudget struct {
	WorkloadRuns       int `json:"workload_runs"`
	MeasurementSeconds int `json:"measurement_seconds"`
}
type Plan struct {
	SchemaVersion         int                `json:"schema_version"`
	ProtocolVersion       int                `json:"protocol_version"`
	Kind                  string             `json:"kind"`
	Preliminary           bool               `json:"preliminary"`
	E09Rates              []float64          `json:"e09_rates"`
	E09Source             *ArtifactReference `json:"e09_source"`
	RegistrationSHA256    string             `json:"registration_sha256"`
	PrimaryBlocks         int                `json:"primary_blocks"`
	WarmupSeconds         int                `json:"warmup_seconds"`
	DrainSeconds          int                `json:"drain_seconds"`
	CooldownSeconds       int                `json:"cooldown_seconds"`
	OrderSeed             uint64             `json:"schedule_order_seed"`
	OrderAlgorithm        string             `json:"order_algorithm"`
	WorkloadRuns          int                `json:"workload_runs"`
	SeriesCounts          map[string]int     `json:"series_counts"`
	MeasurementSeconds    int                `json:"measurement_seconds"`
	PhaseSeconds          int                `json:"phase_seconds"`
	WorkloadBudgetSeconds int                `json:"workload_budget_seconds"`
	E10                   E10Budget          `json:"e10_extra"`
	Reproduction          ReproductionBudget `json:"reproduction_extra"`
	ExcludedCosts         []string           `json:"excluded_costs"`
	Prerequisites         []string           `json:"unverified_prerequisites"`
	Jobs                  []Job              `json:"jobs"`
}
type method struct {
	id routing.PolicyID
	v  routing.Variant
}

func (m method) key() string { return string(m.id) + "/" + string(m.v) }

func BuildPlan(c PlanOptions) (Plan, error) {
	if c.Mode == "" {
		c.Mode = Budget
	}
	if c.Mode != Budget && c.Mode != Registered {
		return Plan{}, errors.New("unknown plan mode")
	}
	if c.Mode == Registered {
		if c.Registration == nil || !c.Registration.matches(c) {
			return Plan{}, errors.New("registered plan requires verified, matching frozen parameters")
		}
	} else if c.Registration != nil {
		return Plan{}, errors.New("registration cannot be used in budget mode")
	}
	if c.E09Rates == nil {
		c.E09Rates = []float64{.8, 1, 1.2}
	}
	if err := validateRates(c.E09Rates); err != nil {
		return Plan{}, err
	}
	if c.PrimaryBlocks != 10 && c.PrimaryBlocks != 20 {
		return Plan{}, errors.New("primary blocks must be 10 or 20")
	}
	for _, seconds := range []int{c.WarmupSeconds, c.DrainSeconds, c.CooldownSeconds} {
		if seconds < 0 || seconds > 86400 {
			return Plan{}, errors.New("invalid phase budget")
		}
	}
	p := Plan{SchemaVersion: 1, ProtocolVersion: 2, Kind: "protocol2_budget_plan", PrimaryBlocks: c.PrimaryBlocks,
		Preliminary: true, E09Rates: append([]float64(nil), c.E09Rates...),
		WarmupSeconds: c.WarmupSeconds, DrainSeconds: c.DrainSeconds, CooldownSeconds: c.CooldownSeconds, OrderSeed: c.OrderSeed,
		OrderAlgorithm: "stratified-cyclic-PCG-FNV1a-v1", SeriesCounts: make(map[string]int),
		E10: E10Budget{180, 60, 1800}, Reproduction: ReproductionBudget{36, 11520},
		ExcludedCosts: []string{"startup", "invalid_repeats", "pilot", "calibration", "E10_micro_duration", "E10_phases", "reproduction_phases", "storage"},
		Prerequisites: []string{"main_budget_authorization", "frozen_commit_configs_seeds_n", "C_ref", "generator_VU_feasibility", "precision_gate", "resource_isolation", "artifact_backup"}}
	if c.Mode == Registered {
		p.Kind, p.Preliminary, p.RegistrationSHA256 = "protocol2_registered_plan", false, c.Registration.hash
		if source := c.Registration.config.E09Source; source != nil {
			copy := *source
			p.E09Source = &copy
			p.Prerequisites = append(p.Prerequisites, "pilot_selection_scientific_review")
		}
	}
	g3 := []method{{routing.P2CLIF, routing.Default}, {routing.P2CPeakEWMA, routing.Default}, {routing.P2CDAE, routing.Default}}
	g4 := append(append([]method(nil), g3...), method{routing.P2CDAE, routing.NoAge})
	seen := map[string]bool{}
	add := func(series, profile string, scenarios []string, methods []method, repeats int, alpha *float64) error {
		for _, scenario := range scenarios {
			duration := 300
			switch scenario {
			case "E02":
				duration = 420
			case "E07":
				duration = 360
			case "E08":
				duration = 480
			}
			cell := profile + "/" + scenario
			if alpha != nil {
				cell += "/alpha-" + strconv.FormatFloat(*alpha, 'g', -1, 64)
			}
			for b := 2001; b < 2001+repeats; b++ {
				for _, m := range methods {
					key := fmt.Sprintf("%s/%d/%s", cell, b, m.key())
					if seen[key] {
						return fmt.Errorf("duplicate comparator: %s", key)
					}
					seen[key] = true
					job := Job{PlanKey: key, CellKey: cell, Series: series, Profile: profile, Scenario: scenario, E09Alpha: alpha,
						Algorithm: m.id, Variant: m.v, Block: b, MeasurementSeconds: duration,
						Seeds: Seeds{uint64(b), uint64(b + 100000), uint64(b + 200000), uint64(b + 300000)}}
					p.Jobs = append(p.Jobs, job)
					p.SeriesCounts[series]++
					p.MeasurementSeconds += duration
				}
			}
		}
		return nil
	}
	var err error
	err = errors.Join(err, add("S1", "delay", []string{"E01", "E03", "E04", "E05a", "E07", "E11"}, g4, c.PrimaryBlocks, nil))
	err = errors.Join(err, add("S2", "delay", []string{"E02", "E08", "E05b", "E06b"}, g3, 5, nil))
	for _, alpha := range p.E09Rates {
		err = errors.Join(err, add("S3", "delay", []string{"E09"}, g3, 5, &alpha))
	}
	err = errors.Join(err, add("S4a", "delay", []string{"E05a", "E07", "E11"}, []method{{routing.P2CPeakEWMA, routing.WithAge}}, c.PrimaryBlocks, nil))
	err = errors.Join(err, add("S4b", "delay", []string{"E07", "E08"}, []method{{routing.P2CDAE, routing.Single}}, 5, nil))
	err = errors.Join(err, add("S4c", "delay", []string{"E07"}, []method{{routing.P2CDAE, routing.NoExplore}, {routing.P2CPeakEWMA, routing.NoExplore}}, 5, nil))
	err = errors.Join(err, add("S5a", "delay", []string{"E01", "E05a"}, []method{{routing.RoundRobin, routing.Default}, {routing.Random, routing.Default}, {routing.LeastInflight, routing.Default}}, 3, nil))
	err = errors.Join(err, add("S5b", "delay", []string{"E01", "E05a"}, []method{{routing.P2CEWMA, routing.Default}}, 5, nil))
	err = errors.Join(err, add("S6", "cpu", []string{"E01", "E05a"}, g3, 5, nil))
	err = errors.Join(err, add("S7", "delay", []string{"E11b"}, g3, 5, nil))
	if err != nil {
		return Plan{}, err
	}
	p.WorkloadRuns = len(p.Jobs)
	p.PhaseSeconds = p.WorkloadRuns * (c.WarmupSeconds + c.DrainSeconds + c.CooldownSeconds)
	p.WorkloadBudgetSeconds = p.MeasurementSeconds + p.PhaseSeconds
	p.Jobs = pairedOrder(p.Jobs, c.OrderSeed)
	return p, nil
}

func validateRates(rates []float64) error {
	if len(rates) != 3 {
		return errors.New("E09 requires exactly three rates")
	}
	for i, rate := range rates {
		if math.IsNaN(rate) || math.IsInf(rate, 0) || rate <= 0 || (i > 0 && rate <= rates[i-1]) {
			return errors.New("E09 rates must be finite, positive and strictly increasing")
		}
	}
	return nil
}

// All methods of a cell/block remain contiguous. Different method-set strata
// use balanced cyclic positions; a separate shuffle permutes complete groups.
func pairedOrder(jobs []Job, seed uint64) []Job {
	groups := make(map[string][]Job)
	for _, job := range jobs {
		key := fmt.Sprintf("%s/%04d", job.CellKey, job.Block)
		groups[key] = append(groups[key], job)
	}
	keys := make([]string, 0, len(groups))
	for key := range groups {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	type orderState struct {
		permutation []int
		rotation    int
	}
	states := map[string]*orderState{}
	for _, key := range keys {
		group := groups[key]
		sort.Slice(group, func(i, j int) bool {
			return (method{group[i].Algorithm, group[i].Variant}).key() < (method{group[j].Algorithm, group[j].Variant}).key()
		})
		names := make([]string, len(group))
		for i, job := range group {
			names[i] = (method{job.Algorithm, job.Variant}).key()
		}
		stratum := group[0].CellKey + "|" + strings.Join(names, ",")
		state := states[stratum]
		if state == nil {
			h := fnv.New64a()
			_, _ = h.Write([]byte(stratum))
			rng := rand.New(rand.NewPCG(h.Sum64()^seed, group[0].Seeds.Order))
			state = &orderState{permutation: rng.Perm(len(group)), rotation: rng.IntN(len(group))}
			states[stratum] = state
		}
		ordered := make([]Job, len(group))
		for position := range ordered {
			job := group[state.permutation[(position+state.rotation)%len(group)]]
			job.OrderStratum, job.Position = stratum, position
			ordered[position] = job
		}
		state.rotation++
		groups[key] = ordered
	}
	rng := rand.New(rand.NewPCG(seed, 0x4152525f504c414e))
	rng.Shuffle(len(keys), func(i, j int) { keys[i], keys[j] = keys[j], keys[i] })
	ordered := make([]Job, 0, len(jobs))
	for _, key := range keys {
		ordered = append(ordered, groups[key]...)
	}
	return ordered
}
