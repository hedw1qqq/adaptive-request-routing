package experiment

import (
	"bytes"
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"gopkg.in/yaml.v3"
)

func fixtureConfig(t *testing.T) []byte {
	t.Helper()
	b, err := os.ReadFile("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestConfigLoadExactAndStrict(t *testing.T) {
	b := fixtureConfig(t)
	c, err := DecodeConfig(b, ".json")
	if err != nil {
		t.Fatal(err)
	}
	if c.Seeds.Workload != 1001 || c.Arrivals.StartRateRPS == nil || *c.Arrivals.StartRateRPS != 500 || c.Arrivals.Stages[0].Transition != "hold" {
		t.Fatal("normalization", c)
	}
	maxSeed := bytes.Replace(b, []byte(`"workload": 1001`), []byte(`"workload": 18446744073709551615`), 1)
	if exact, err := DecodeConfig(maxSeed, ".json"); err != nil || exact.Seeds.Workload != ^uint64(0) {
		t.Fatal("uint64 precision", err)
	}
	for name, body := range map[string][]byte{
		"duplicate":         bytes.Replace(b, []byte(`"workers": 4`), []byte(`"workers": 4, "workers": 4`), 1),
		"escaped duplicate": bytes.Replace(b, []byte(`"workers": 4`), []byte(`"workers": 4, "w\u006frkers": 4`), 1),
		"case":              bytes.Replace(b, []byte(`"workers"`), []byte(`"Workers"`), 1),
		"null":              bytes.Replace(b, []byte(`"workers": 4`), []byte(`"workers": null`), 1),
		"missing":           bytes.Replace(b, []byte(`"workers": 4,`), nil, 1),
		"unknown":           bytes.Replace(b, []byte(`"workers": 4`), []byte(`"workers": 4, "hidden": 1`), 1),
		"overflow":          bytes.Replace(maxSeed, []byte(`18446744073709551615`), []byte(`18446744073709551616`), 1),
		"trailing":          append(bytes.Clone(b), []byte(` {}`)...),
		"large":             []byte(strings.Repeat(" ", MaxConfigBytes+1)),
		"deep":              []byte(strings.Repeat("[", 65) + "0" + strings.Repeat("]", 65)),
	} {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeConfig(body, ".json"); err == nil {
				t.Fatal("invalid input accepted")
			}
		})
	}
}

func TestConfigSemanticValidation(t *testing.T) {
	b := fixtureConfig(t)
	for name, oldNew := range map[string][2]string{
		"duplicate replica":     {`"id": "replica-2"`, `"id": "replica-1"`},
		"duplicate URL":         {`http://replica-2:8080`, `http://replica-1:8080`},
		"origin":                {`http://replica-2:8080`, `http://u:p@replica-2:8080/path`},
		"count":                 {`"count": 4`, `"count": 3`},
		"VU":                    {`"max_vus": 1875`, `"max_vus": 1`},
		"deadlines":             {`"router_ms": 2000`, `"router_ms": 2500`},
		"probe":                 {`"probe_timeout_ms": 100`, `"probe_timeout_ms": 201`},
		"tau":                   {`"tau_fast_ms": 500`, `"tau_fast_ms": 6000`},
		"no age":                {`"variant": "default"`, `"variant": "no_age"`},
		"CPU":                   {`"profile": "delay"`, `"profile": "cpu"`},
		"demand":                {`"short_ms": 10`, `"short_ms": 11`},
		"fractional rate":       {`"rate_rps": 500`, `"rate_rps": 500.5`},
		"sub millisecond stage": {`"duration_s": 300`, `"duration_s": 0.0001`},
		"unsafe duration":       {`"tau_fast_ms": 500`, `"tau_fast_ms": 1e30`},
		"blank id":              {`"experiment_id": "synthetic_test_fixture"`, `"experiment_id": " "`},
	} {
		t.Run(name, func(t *testing.T) {
			body := bytes.Replace(b, []byte(oldNew[0]), []byte(oldNew[1]), 1)
			if _, err := DecodeConfig(body, ".json"); err == nil {
				t.Fatal("invalid config accepted")
			}
		})
	}
}

func TestInitialStatesAreExplicitAndValidated(t *testing.T) {
	c, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	if len(c.InitialStates) != 4 || c.InitialStates[3].State.ServiceMultiplier != 1 {
		t.Fatal("legacy healthy initialization", c.InitialStates)
	}
	for _, mutate := range []func(*Config){
		func(c *Config) { c.InitialStates = []InitialState{} },
		func(c *Config) { c.InitialStates = c.InitialStates[:3] },
		func(c *Config) { c.InitialStates[1].ReplicaID = c.InitialStates[0].ReplicaID },
		func(c *Config) { c.InitialStates[3].State.ServiceMultiplier = 0 },
		func(c *Config) { c.InitialStates[3].State.FailProbability = 2 },
	} {
		c, err := DecodeConfig(fixtureConfig(t), ".json")
		if err != nil {
			t.Fatal(err)
		}
		mutate(&c)
		b, err := json.Marshal(c)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := DecodeConfig(b, ".json"); err == nil {
			t.Fatal("invalid initial states accepted", string(b))
		}
	}
}

func TestYAMLConfigAndForbiddenFeatures(t *testing.T) {
	// JSON is a YAML subset; this also checks exact large integers in the YAML parser.
	b := bytes.Replace(fixtureConfig(t), []byte(`"workload": 1001`), []byte(`"workload": 18446744073709551615`), 1)
	c, err := DecodeConfig(b, ".yaml")
	if err != nil || c.Seeds.Workload != ^uint64(0) {
		t.Fatal("YAML boundary", err)
	}
	var value map[string]any
	if err := yaml.Unmarshal(b, &value); err != nil {
		t.Fatal(err)
	}
	actualYAML, err := yaml.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	if c, err := DecodeConfig(actualYAML, ".yml"); err != nil || c.Seeds.Workload != ^uint64(0) {
		t.Fatal("block YAML boundary", err)
	}
	for _, body := range []string{"a: 1\na: 2", "a: &x 1\nb: *x", "a: {<<: {b: 1}}", "1: a", "a: .nan", "a: 1\n---\nb: 2", "a: !!timestamp 2026-10-10"} {
		if _, err := DecodeConfig([]byte(body), ".yaml"); err == nil {
			t.Fatal("YAML feature accepted", body)
		}
	}
}

func TestResolvedPolicyZerosAndTypedIrrelevantFields(t *testing.T) {
	base, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		algorithm routing.PolicyID
		variant   routing.Variant
		policy    PolicyConfig
	}{
		{routing.P2CDAE, routing.NoAge, PolicyConfig{TauFastMS: 500, TauSlowMS: 5000, PriorMS: 10, MinMS: .001, Epsilon: .02, Beta: 0}},
		{routing.P2CDAE, routing.NoExplore, PolicyConfig{TauFastMS: 500, TauSlowMS: 5000, PriorMS: 10, MinMS: .001, Epsilon: 0, Beta: .5}},
		{routing.P2CPeakEWMA, routing.Default, PolicyConfig{TauMS: 5000, Epsilon: .02, Beta: 0}},
		{routing.P2CPeakEWMA, routing.NoExplore, PolicyConfig{TauMS: 5000, Epsilon: 0, Beta: 0}},
		{routing.P2CEWMA, routing.Default, PolicyConfig{TauMS: 2000, PriorMS: 10, MinMS: .001, Epsilon: .02}},
		{routing.RoundRobin, routing.Default, PolicyConfig{}},
	} {
		c := base
		c.Algorithm = tc.algorithm
		c.Variant = tc.variant
		c.Policy = tc.policy
		b, err := json.Marshal(c)
		if err != nil {
			t.Fatal(err)
		}
		if again, err := DecodeConfig(b, ".json"); err != nil || again.Policy != c.Policy {
			t.Fatal("zero/field roundtrip", string(b), err)
		}
		c.Policy.TauMS = 1
		if c.Algorithm == routing.P2CPeakEWMA || c.Algorithm == routing.P2CEWMA {
			c.Policy.TauFastMS = 1
		}
		if err := c.Validate(); err == nil {
			t.Fatal("irrelevant policy field hidden by marshaling")
		}
	}
}

func TestLoadResolutionRampStepAndPeriodic(t *testing.T) {
	base, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name        string
		start       int
		stages      []ArrivalStage
		want        []LoadStage
		measurement int64
	}{
		{"ramp", 200, []ArrivalStage{{DurationS: 420, RateRPS: 1100, Transition: "ramp"}}, []LoadStage{{30000, 300}, {0, 200}, {60000, 200}, {420000, 1100}}, 420000},
		{"spike", 400, []ArrivalStage{{60, 400, "hold"}, {30, 1100, "hold"}, {210, 400, "hold"}}, []LoadStage{{30000, 300}, {0, 400}, {60000, 400}, {60000, 400}, {0, 1100}, {30000, 1100}, {0, 400}, {210000, 400}}, 300000},
		{"periodic", 300, []ArrivalStage{{30, 300, "hold"}, {30, 900, "hold"}, {30, 300, "hold"}}, []LoadStage{{30000, 300}, {60000, 300}, {30000, 300}, {0, 900}, {30000, 900}, {0, 300}, {30000, 300}}, 90000},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c := base
			c.Arrivals.StartRateRPS = &tc.start
			c.Arrivals.Stages = tc.stages
			r, err := ResolveLoad(c, ResolveOptions{RunID: "synthetic_test_fixture", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 90, DrainSeconds: 5})
			if err != nil {
				t.Fatal(err)
			}
			got, _ := json.Marshal(r.LoadPlan.Stages)
			want, _ := json.Marshal(tc.want)
			if !bytes.Equal(got, want) || r.MeasurementStartOffsetMS != 90000 || r.MeasurementEndOffsetMS != 90000+tc.measurement || r.ResearchResults {
				t.Fatal(string(got), string(want), r)
			}
			if r.LoadPlan.WorkloadSeed != "1001" || r.LoadPlan.GracefulStopMS != 5000 {
				t.Fatal("identity/drain", r.LoadPlan)
			}
		})
	}
	for _, opts := range []ResolveOptions{
		{RunID: " ", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 90, DrainSeconds: 5},
		{RunID: "x", Endpoint: "http://u:p@router/v1/work", WarmupSeconds: 90, DrainSeconds: 5},
		{RunID: "x", Endpoint: "http://router/v1/work", WarmupSeconds: -1, DrainSeconds: 5},
		{RunID: "x", Endpoint: "http://router/v1/work", WarmupSeconds: 90, DrainSeconds: 1},
	} {
		if _, err := ResolveLoad(base, opts); err == nil {
			t.Fatal("invalid resolution accepted", opts)
		}
	}
}

func TestProtocolWarmupAndShortFunctionalWarmup(t *testing.T) {
	c, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		seconds int
		want    []LoadStage
	}{
		{0, []LoadStage{{300000, 500}}},
		{10, []LoadStage{{10000, 300}, {0, 500}, {300000, 500}}},
		{90, []LoadStage{{30000, 300}, {0, 500}, {60000, 500}, {300000, 500}}},
		{180, []LoadStage{{30000, 300}, {0, 500}, {150000, 500}, {300000, 500}}},
	} {
		r, err := ResolveLoad(c, ResolveOptions{RunID: "warmup_fixture", Endpoint: "http://router/v1/work", WarmupSeconds: tc.seconds, DrainSeconds: 5})
		if err != nil {
			t.Fatal(err)
		}
		got, _ := json.Marshal(r.LoadPlan.Stages)
		want, _ := json.Marshal(tc.want)
		if !bytes.Equal(got, want) || r.MeasurementStartOffsetMS != int64(tc.seconds)*1000 {
			t.Fatal(tc.seconds, string(got), string(want))
		}
	}
}
