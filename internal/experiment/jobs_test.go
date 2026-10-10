package experiment

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"sync"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

func canonicalOptions() PlanOptions {
	return PlanOptions{PrimaryBlocks: 10, WarmupSeconds: 90, DrainSeconds: 5, CooldownSeconds: 30, OrderSeed: 300000}
}

func TestJobResolutionSchemaGuards(t *testing.T) {
	r, err := NewJobResolver(canonicalOptions(), commonTemplate(t))
	if err != nil {
		t.Fatal(err)
	}
	got := resolveKey(t, r, "delay/E05a/2001/p2c_dae/default")
	b, _ := json.Marshal(got)
	value, err := strictJSON(b)
	if err != nil {
		t.Fatal(err)
	}
	if err := schemas.Validate("job-resolution", value); err != nil {
		t.Fatal(err)
	}
	for _, change := range []string{"unknown", "eligible", "hash", "missing"} {
		v, _ := strictJSON(b)
		doc := v.(map[string]any)
		switch change {
		case "unknown":
			doc["extra"] = true
		case "eligible":
			doc["h2_eligible"] = true
		case "hash":
			doc["template_config_sha256"] = "x"
		case "missing":
			delete(doc, "plan")
		}
		if err := schemas.Validate("job-resolution", doc); err == nil {
			t.Fatal("invalid bundle accepted", change)
		}
	}
}
func commonTemplate(t *testing.T) Config {
	t.Helper()
	c, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	return c
}
func resolveKey(t *testing.T, r *JobResolver, key string) JobResolution {
	t.Helper()
	got, err := r.Resolve(key, LoadIdentity{RunID: "synthetic_job_fixture", Endpoint: "http://router:8080/v1/work"})
	if err != nil {
		t.Fatal(key, err)
	}
	return got
}

func TestCanonicalScenarioSpecification(t *testing.T) {
	r, err := NewJobResolver(canonicalOptions(), commonTemplate(t))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		scenario    string
		start       int
		stages      []ArrivalStage
		multipliers []float64
		eventTimes  []float64
		targets     [][]string
		eventTypes  []string
		short, long float64
	}{
		{"E01", 500, []ArrivalStage{{300, 500, "hold"}}, []float64{1, 1, 1, 1}, nil, nil, nil, 10, 10},
		{"E02", 200, []ArrivalStage{{420, 1100, "ramp"}}, []float64{1, 1, 1, 1}, nil, nil, nil, 10, 10},
		{"E03", 400, []ArrivalStage{{60, 400, "hold"}, {30, 1100, "hold"}, {210, 400, "hold"}}, []float64{1, 1, 1, 1}, nil, nil, nil, 10, 10},
		{"E04", 500, []ArrivalStage{{300, 500, "hold"}}, []float64{1, 1, 2, 4}, nil, nil, nil, 10, 10},
		{"E05a", 700, []ArrivalStage{{300, 700, "hold"}}, []float64{1, 1, 1, 1}, []float64{60, 180}, [][]string{{"replica-4"}, {"replica-4"}}, []string{"state", "state"}, 10, 10},
		{"E05b", 500, []ArrivalStage{{300, 500, "hold"}}, []float64{1, 1, 1, 1}, []float64{60, 180}, [][]string{{"replica-3", "replica-4"}, {"replica-3", "replica-4"}}, []string{"state", "state"}, 10, 10},
		{"E06b", 500, []ArrivalStage{{300, 500, "hold"}}, []float64{1, 1, 1, 1}, []float64{60, 120}, [][]string{{"replica-4"}, {"replica-4"}}, []string{"stop", "start"}, 10, 10},
		{"E07", 500, []ArrivalStage{{360, 500, "hold"}}, []float64{1, 1, 1, 5}, []float64{120}, [][]string{{"replica-4"}}, []string{"state"}, 10, 10},
		{"E11", 700, []ArrivalStage{{300, 700, "hold"}}, []float64{1, 1, 1, 1}, []float64{60, 180}, [][]string{{"replica-4"}, {"replica-4"}}, []string{"state", "state"}, 5, 105},
		{"E11b", 700, []ArrivalStage{{300, 700, "hold"}}, []float64{1, 1, 1, 1}, []float64{60, 180}, [][]string{{"replica-4"}, {"replica-4"}}, []string{"state", "state"}, 6, 86},
	} {
		t.Run(tc.scenario, func(t *testing.T) {
			got := resolveKey(t, r, "delay/"+tc.scenario+"/2001/p2c_dae/default")
			c := got.Config
			if *c.Arrivals.StartRateRPS != tc.start || !reflect.DeepEqual(c.Arrivals.Stages, tc.stages) || c.Workload.ShortMS != tc.short || c.Workload.LongMS != tc.long {
				t.Fatal("arrival/workload", c)
			}
			if len(c.Events) != len(tc.eventTimes) {
				t.Fatal(c.Events)
			}
			for i, event := range c.Events {
				if event.OffsetS != tc.eventTimes[i] || !reflect.DeepEqual(event.ReplicaIDs, tc.targets[i]) || event.Type != tc.eventTypes[i] {
					t.Fatal(event)
				}
				if event.Type == "state" {
					want := 1.
					if i == 0 && tc.scenario != "E07" {
						want = 5
					}
					if event.State.ServiceMultiplier != want || !event.State.Available || event.State.FailProbability != 0 {
						t.Fatal("fault state", event)
					}
				} else if event.State != nil {
					t.Fatal("process event has state")
				}
			}
			for i, state := range c.InitialStates {
				if state.ReplicaID != c.Replicas.Endpoints[i].ID || state.State.ServiceMultiplier != tc.multipliers[i] || !state.State.Available || state.State.FailProbability != 0 {
					t.Fatal("initial", state)
				}
			}
			if tc.short != 10 && (c.Workload.LongFraction != .05 || c.Workload.Distribution != "mixture") {
				t.Fatal("mixture", c.Workload)
			}
		})
	}
	periodic := resolveKey(t, r, "delay/E08/2001/p2c_dae/default")
	if len(periodic.Config.Arrivals.Stages) != 16 || periodic.MeasurementEndOffsetMS != 570000 {
		t.Fatal(periodic)
	}
	for i, s := range periodic.Config.Arrivals.Stages {
		rate := 300
		if i%2 == 1 {
			rate = 900
		}
		if s.DurationS != 30 || s.RateRPS != rate || s.Transition != "hold" {
			t.Fatal(i, s)
		}
	}
}

func TestCanonicalMatrixAndMatchedPair(t *testing.T) {
	base := commonTemplate(t)
	cpu := commonTemplate(t)
	cpu.Workload.Profile = "cpu"
	cpu.Workload.CPUIterations = 1000
	cpu.Arrivals.ReferenceCapacityRPS = 500
	before, _ := json.Marshal(base)
	for _, n := range []int{10, 20} {
		opts := canonicalOptions()
		opts.PrimaryBlocks = n
		p, err := BuildPlan(opts)
		if err != nil {
			t.Fatal(err)
		}
		delayResolver, err := NewJobResolver(opts, base)
		if err != nil {
			t.Fatal(err)
		}
		cpuResolver, err := NewJobResolver(opts, cpu)
		if err != nil {
			t.Fatal(err)
		}
		for _, j := range p.Jobs {
			r := delayResolver
			if j.Profile == "cpu" {
				r = cpuResolver
			}
			got := resolveKey(t, r, j.PlanKey)
			if !reflect.DeepEqual(got.Job, j) || got.Config.Seeds != j.Seeds || got.Config.Observations.Seed != uint64(j.Block+400000) || got.ResearchResults || got.H2Eligible || len(got.UnverifiedPrerequisites) == 0 {
				t.Fatal("binding/seeds/eligibility", j, got)
			}
			if got.MeasurementEndOffsetMS-got.MeasurementStartOffsetMS != int64(j.MeasurementSeconds)*1000 || got.Plan.PrimaryBlocks != n || got.Plan.ScheduleOrderSeed != 300000 {
				t.Fatal("phases", j)
			}
		}
		for _, scenario := range []string{"E01", "E03", "E04", "E05a", "E07", "E11"} {
			a := resolveKey(t, delayResolver, "delay/"+scenario+"/2001/p2c_dae/default")
			b := resolveKey(t, delayResolver, "delay/"+scenario+"/2001/p2c_dae/no_age")
			if a.Config.Policy.Beta != .5 || b.Config.Policy.Beta != 0 {
				t.Fatal("beta")
			}
			b.Config.Variant = a.Config.Variant
			b.Config.Policy.Beta = a.Config.Policy.Beta
			if !reflect.DeepEqual(a.Config, b.Config) || !reflect.DeepEqual(a.LoadPlan, b.LoadPlan) {
				t.Fatal("matched pair differs beyond label/beta", scenario)
			}
		}
	}
	after, _ := json.Marshal(base)
	if string(before) != string(after) {
		t.Fatal("template mutated")
	}
}

func TestCanonicalValidationAndOwnership(t *testing.T) {
	c := commonTemplate(t)
	for name, mutate := range map[string]func(*Config){
		"tuned policy":     func(c *Config) { c.Policy.TauFastMS = 600 },
		"variant template": func(c *Config) { c.Variant = routing.NoAge; c.Policy.Beta = 0 },
		"workers":          func(c *Config) { c.Replicas.Workers = 5 },
		"deadline":         func(c *Config) { c.Deadlines.RouterMS = 2100 },
		"initial":          func(c *Config) { c.InitialStates[3].State.ServiceMultiplier = 5 },
		"endpoint order":   func(c *Config) { c.Replicas.Endpoints[0].ID = "different"; c.InitialStates[0].ReplicaID = "different" },
	} {
		t.Run(name, func(t *testing.T) {
			copy := commonTemplate(t)
			mutate(&copy)
			if _, err := NewJobResolver(canonicalOptions(), copy); err == nil {
				t.Fatal("noncanonical template accepted")
			}
		})
	}
	r, err := NewJobResolver(canonicalOptions(), c)
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"delay/E06a/2001/p2c_dae/default", "delay/E10/2001/p2c_dae/default", "delay/E01/1001/p2c_dae/default", "delay/E01/2001/unknown/default", "cpu/E01/2001/p2c_dae/default"} {
		if _, err := r.Resolve(key, LoadIdentity{RunID: "x", Endpoint: "http://router/v1/work"}); err == nil {
			t.Fatal("unknown/profile mismatch accepted", key)
		}
	}
	got := resolveKey(t, r, "delay/E07/2001/p2c_dae/default")
	got.Config.InitialStates[3].State.ServiceMultiplier = 999
	got.Config.Replicas.Endpoints[0].URL = "changed"
	got.Config.Events[0].ReplicaIDs[0] = "changed"
	again := resolveKey(t, r, "delay/E07/2001/p2c_dae/default")
	if again.Config.InitialStates[3].State.ServiceMultiplier != 5 || again.Config.Replicas.Endpoints[0].URL == "changed" || again.Config.Events[0].ReplicaIDs[0] == "changed" {
		t.Fatal("returned value mutated resolver")
	}
}

func TestCanonicalRoundingAndConcurrentReads(t *testing.T) {
	c := commonTemplate(t)
	c.Arrivals.ReferenceCapacityRPS = 1001
	r, err := NewJobResolver(canonicalOptions(), c)
	if err != nil {
		t.Fatal(err)
	}
	got := resolveKey(t, r, "delay/E01/2001/p2c_dae/default")
	if *got.Config.Arrivals.StartRateRPS != 501 || got.LoadPlan.StartRateRPS != 300 {
		t.Fatal("actual rounded rate", got.LoadPlan)
	}
	var wg sync.WaitGroup
	for range 16 {
		wg.Go(func() {
			resolved, err := r.Resolve("delay/E01/2001/p2c_dae/no_age", LoadIdentity{RunID: "concurrent_fixture", Endpoint: "http://router/v1/work"})
			if err != nil || resolved.Config.Policy.Beta != 0 || *resolved.Config.Arrivals.StartRateRPS != 501 {
				t.Error("concurrent resolution", err)
			}
		})
	}
	wg.Wait()
	for _, capacity := range []float64{.1, 1e12} {
		c.Arrivals.ReferenceCapacityRPS = capacity
		r, err := NewJobResolver(canonicalOptions(), c)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := r.Resolve("delay/E01/2001/p2c_dae/default", LoadIdentity{RunID: "out_of_range", Endpoint: "http://router/v1/work"}); err == nil {
			t.Fatal("rounded rate range", capacity)
		}
	}
}

func TestCanonicalRegisteredE09Binding(t *testing.T) {
	file, _ := writeRegistrationFixture(t, true)
	dir := filepath.Dir(file)
	rates := []float64{.65, .85, 1.05}
	registration, err := LoadRegistration(file)
	if err != nil {
		t.Fatal(err)
	}
	r, err := NewJobResolver(registration.Options(), commonTemplate(t))
	if err != nil {
		t.Fatal(err)
	}
	got := resolveKey(t, r, "delay/E09/alpha-0.65/2001/p2c_dae/default")
	if *got.Config.Arrivals.StartRateRPS != 650 || got.Plan.RegistrationSHA256 == "" || got.Plan.E09Source == nil || !reflect.DeepEqual(got.Plan.E09Rates, rates) || got.Plan.Preliminary || got.H2Eligible || got.ResearchResults || len(got.TemplateConfigSHA256) != 64 {
		t.Fatal("registered binding", got)
	}
	got.Plan.E09Rates[0] = 999
	got.Plan.E09Source.Path = "changed"
	*got.Job.E09Alpha = 999
	if second := resolveKey(t, r, "delay/E09/alpha-0.65/2001/p2c_dae/default"); second.Plan.E09Rates[0] != .65 || second.Plan.E09Source.Path == "changed" || *second.Job.E09Alpha != .65 {
		t.Fatal("binding alias")
	}
	// The opaque registration still checks its original file hashes at loading.
	if err := os.WriteFile(filepath.Join(dir, "raw.jsonl"), []byte(strings.Repeat("changed", 3)), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadRegistration(file); err == nil {
		t.Fatal("tampered provenance accepted")
	}
}
