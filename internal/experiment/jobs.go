package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"slices"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

type LoadIdentity struct{ RunID, Endpoint string }
type PlanBinding struct {
	Kind               string             `json:"kind"`
	Preliminary        bool               `json:"preliminary"`
	PrimaryBlocks      int                `json:"primary_blocks"`
	WarmupSeconds      int                `json:"warmup_seconds"`
	DrainSeconds       int                `json:"drain_seconds"`
	CooldownSeconds    int                `json:"cooldown_seconds"`
	ScheduleOrderSeed  uint64             `json:"schedule_order_seed"`
	OrderAlgorithm     string             `json:"order_algorithm"`
	RegistrationSHA256 string             `json:"registration_sha256"`
	E09Rates           []float64          `json:"e09_rates"`
	E09Source          *ArtifactReference `json:"e09_source"`
}
type JobResolution struct {
	LoadResolution
	Job                     Job         `json:"job"`
	Plan                    PlanBinding `json:"plan"`
	TemplateConfigSHA256    string      `json:"template_config_sha256"`
	H2Eligible              bool        `json:"h2_eligible"`
	UnverifiedPrerequisites []string    `json:"unverified_prerequisites"`
}

// JobResolver owns a canonical plan and an immutable normalized template.
// It does not accept caller-supplied jobs or attest calibration/eligibility.
type JobResolver struct {
	jobs          map[string]Job
	plan          PlanBinding
	template      []byte
	templateHash  string
	prerequisites []string
}

func NewJobResolver(options PlanOptions, common Config) (*JobResolver, error) {
	if err := common.Validate(); err != nil {
		return nil, err
	}
	if err := validateCommonTemplate(common); err != nil {
		return nil, err
	}
	plan, err := BuildPlan(options)
	if err != nil {
		return nil, err
	}
	b, err := json.Marshal(common)
	if err != nil {
		return nil, err
	}
	hash := sha256.Sum256(b)
	r := &JobResolver{jobs: make(map[string]Job, len(plan.Jobs)), template: b, templateHash: hex.EncodeToString(hash[:]), prerequisites: slices.Clone(plan.Prerequisites),
		plan: PlanBinding{Kind: plan.Kind, Preliminary: plan.Preliminary, PrimaryBlocks: plan.PrimaryBlocks, WarmupSeconds: plan.WarmupSeconds, DrainSeconds: plan.DrainSeconds, CooldownSeconds: plan.CooldownSeconds, ScheduleOrderSeed: plan.OrderSeed, OrderAlgorithm: plan.OrderAlgorithm, RegistrationSHA256: plan.RegistrationSHA256, E09Rates: slices.Clone(plan.E09Rates), E09Source: cloneReference(plan.E09Source)}}
	for _, job := range plan.Jobs {
		r.jobs[job.PlanKey] = cloneJob(job)
	}
	return r, nil
}

func validateCommonTemplate(c Config) error {
	if c.Replicas.Count != 4 || c.Replicas.Workers != 4 || c.Replicas.QueueCapacity != 64 || c.Router != (RouterConfig{MaxInflight: 4096, RequestLimitBytes: 4096}) || c.Deadlines != (DeadlinesConfig{RouterMS: 2000, ClientMS: 2500, DialMS: 200}) || c.Health != (HealthConfig{ProbeIntervalMS: 200, ProbeTimeoutMS: 100, Failures: 3, Successes: 2, CooldownMS: 2000}) {
		return errors.New("common template must use protocol2 replica/router/health/deadline defaults")
	}
	for i, e := range c.Replicas.Endpoints {
		if e.ID != fmt.Sprintf("replica-%d", i+1) || c.InitialStates[i].State != (FaultState{ServiceMultiplier: 1, Available: true}) {
			return errors.New("common template requires ordered replica-1..4 and healthy initial states")
		}
	}
	w := c.Workload
	if w.Distribution != "deterministic" || w.MeanServiceMS != 10 || w.ShortMS != 10 || w.LongMS != 10 || w.LongFraction != 0 || w.ResponseBytes != 256 || len(c.Events) != 0 {
		return errors.New("common template requires homogeneous deterministic 10ms/256-byte workload and no events")
	}
	o := c.Observations
	if o.SLOMS != 100 || o.ScrapeIntervalMS != 1000 || o.WindowS != 5 || o.AdaptationWindowS != 10 || o.PairTraceFraction != .01 || o.RawBufferCapacity != 65536 {
		return errors.New("common template must use protocol2 observation defaults")
	}
	defaults, err := routing.ConfigFor(c.Algorithm, routing.Default)
	if err != nil {
		return err
	}
	if c.Variant != routing.Default || c.Policy != policyParameters(defaults) {
		return errors.New("common template policy must use defaults; independent tuning forbidden")
	}
	return nil
}

func policyParameters(c routing.Config) PolicyConfig {
	ms := func(t time.Duration) float64 { return float64(t) / float64(time.Millisecond) }
	if p := c.EWMA; p != nil {
		return PolicyConfig{TauMS: ms(p.Tau), PriorMS: ms(p.Prior), MinMS: ms(p.Min), Epsilon: p.Epsilon}
	}
	if p := c.Peak; p != nil {
		return PolicyConfig{TauMS: ms(p.Tau), Epsilon: p.Epsilon, Beta: p.Beta}
	}
	if p := c.DAE; p != nil {
		return PolicyConfig{TauFastMS: ms(p.TauFast), TauSlowMS: ms(p.TauSlow), PriorMS: ms(p.Prior), MinMS: ms(p.Min), Epsilon: p.Epsilon, Beta: p.Beta}
	}
	return PolicyConfig{}
}

func cloneReference(source *ArtifactReference) *ArtifactReference {
	if source == nil {
		return nil
	}
	c := *source
	return &c
}
func cloneJob(j Job) Job {
	if j.E09Alpha != nil {
		v := *j.E09Alpha
		j.E09Alpha = &v
	}
	return j
}

// Resolve returns independent values. The template's resources/capacity/VUs
// remain common; only the canonical scenario, policy, seeds and states change.
func (r *JobResolver) Resolve(key string, identity LoadIdentity) (JobResolution, error) {
	if r == nil {
		return JobResolution{}, errors.New("nil job resolver")
	}
	j, ok := r.jobs[key]
	if !ok {
		return JobResolution{}, fmt.Errorf("unknown canonical plan key %q", key)
	}
	var c Config
	if err := json.Unmarshal(r.template, &c); err != nil {
		return JobResolution{}, err
	}
	if c.Workload.Profile != j.Profile {
		return JobResolution{}, errors.New("job profile needs its own capacity/CPU calibration template")
	}
	c.Scenario, c.Algorithm, c.Variant, c.Seeds = j.Scenario, j.Algorithm, j.Variant, j.Seeds
	c.Observations.Seed = uint64(j.Block + 400000)
	policy, err := routing.ConfigFor(j.Algorithm, j.Variant)
	if err != nil {
		return JobResolution{}, err
	}
	c.Policy = policyParameters(policy)
	if err := applyScenario(&c, j); err != nil {
		return JobResolution{}, err
	}
	load, err := ResolveLoad(c, ResolveOptions{RunID: identity.RunID, Endpoint: identity.Endpoint, WarmupSeconds: r.plan.WarmupSeconds, DrainSeconds: r.plan.DrainSeconds})
	if err != nil {
		return JobResolution{}, err
	}
	if load.MeasurementEndOffsetMS-load.MeasurementStartOffsetMS != int64(j.MeasurementSeconds)*1000 {
		return JobResolution{}, errors.New("scenario measurement duration differs from canonical plan")
	}
	load.Kind = "protocol2_job_resolution"
	binding := r.plan
	binding.E09Rates = slices.Clone(binding.E09Rates)
	binding.E09Source = cloneReference(binding.E09Source)
	resolved := JobResolution{LoadResolution: load, Job: cloneJob(j), Plan: binding, TemplateConfigSHA256: r.templateHash, UnverifiedPrerequisites: slices.Clone(r.prerequisites)}
	b, err := json.Marshal(resolved)
	if err != nil {
		return JobResolution{}, err
	}
	value, err := strictJSON(b)
	if err != nil {
		return JobResolution{}, err
	}
	if err := schemas.Validate("job-resolution", value); err != nil {
		return JobResolution{}, err
	}
	return resolved, nil
}

func applyScenario(c *Config, j Job) error {
	rate := func(alpha float64) (int, error) {
		value := math.Round(alpha * c.Arrivals.ReferenceCapacityRPS)
		if math.IsNaN(value) || math.IsInf(value, 0) || value < 1 || value > 1e9 {
			return 0, errors.New("rounded scenario rate outside k6 integer range")
		}
		return int(value), nil
	}
	alpha := .5
	switch j.Scenario {
	case "E02":
		alpha = .2
	case "E03":
		alpha = .4
	case "E05a", "E11", "E11b":
		alpha = .7
	case "E08":
		alpha = .3
	case "E09":
		if j.E09Alpha == nil {
			return errors.New("E09 requires planned alpha")
		}
		alpha = *j.E09Alpha
	}
	start, err := rate(alpha)
	if err != nil {
		return err
	}
	c.Arrivals.StartRateRPS = &start
	c.Arrivals.Stages = []ArrivalStage{{DurationS: float64(j.MeasurementSeconds), RateRPS: start, Transition: "hold"}}
	c.Events = []ConfigEvent{}
	for i := range c.InitialStates {
		c.InitialStates[i].State = FaultState{ServiceMultiplier: 1, Available: true}
	}
	stateEvent := func(at float64, ids []string, multiplier float64) ConfigEvent {
		return ConfigEvent{OffsetS: at, EventID: fmt.Sprintf("%s-state-%g", j.Scenario, at), ReplicaIDs: ids, Type: "state", State: &FaultState{ServiceMultiplier: multiplier, Available: true}}
	}
	switch j.Scenario {
	case "E01", "E09":
	case "E02":
		end, err := rate(1.1)
		if err != nil {
			return err
		}
		c.Arrivals.Stages = []ArrivalStage{{DurationS: 420, RateRPS: end, Transition: "ramp"}}
	case "E03":
		peak, err := rate(1.1)
		if err != nil {
			return err
		}
		c.Arrivals.Stages = []ArrivalStage{{60, start, "hold"}, {30, peak, "hold"}, {210, start, "hold"}}
	case "E04":
		c.InitialStates[2].State.ServiceMultiplier = 2
		c.InitialStates[3].State.ServiceMultiplier = 4
	case "E05a", "E05b", "E11", "E11b":
		ids := []string{"replica-4"}
		if j.Scenario == "E05b" {
			ids = []string{"replica-3", "replica-4"}
		}
		c.Events = []ConfigEvent{stateEvent(60, slices.Clone(ids), 5), stateEvent(180, slices.Clone(ids), 1)}
		if j.Scenario == "E11" || j.Scenario == "E11b" {
			c.Workload.Distribution = "mixture"
			c.Workload.LongFraction = .05
			c.Workload.ShortMS, c.Workload.LongMS = 5, 105
			if j.Scenario == "E11b" {
				c.Workload.ShortMS, c.Workload.LongMS = 6, 86
			}
		}
	case "E06b":
		c.Events = []ConfigEvent{{OffsetS: 60, EventID: "E06b-stop-60", ReplicaIDs: []string{"replica-4"}, Type: "stop"}, {OffsetS: 120, EventID: "E06b-start-120", ReplicaIDs: []string{"replica-4"}, Type: "start"}}
	case "E07":
		c.InitialStates[3].State.ServiceMultiplier = 5
		c.Events = []ConfigEvent{stateEvent(120, []string{"replica-4"}, 1)}
	case "E08":
		peak, err := rate(.9)
		if err != nil {
			return err
		}
		c.Arrivals.Stages = make([]ArrivalStage, 16)
		for i := range c.Arrivals.Stages {
			value := start
			if i%2 == 1 {
				value = peak
			}
			c.Arrivals.Stages[i] = ArrivalStage{30, value, "hold"}
		}
	default:
		return fmt.Errorf("unsupported canonical workload scenario %s", j.Scenario)
	}
	return nil
}
