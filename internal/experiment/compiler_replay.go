package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"reflect"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const (
	MaxCompilerReplayInputBytes  = batchInputsMaxBytes
	MaxCompilerReplayOutputBytes = 64 << 20
	MaxCompilerReplayRequests    = 1476
)

// CompilerReplayRequest refers only to a selected job and fresh run identity.
// No requests are sent, and the endpoint is the same fixed endpoint as Resolve.
type CompilerReplayRequest struct {
	BlockIndex int    `json:"block_index"`
	JobIndex   int    `json:"job_index"`
	RunID      string `json:"run_id"`
}

func (*CompilerReplayRequest) RequiredKeys() []string {
	return []string{"block_index", "job_index", "run_id"}
}

type CompilerReplayResolution struct {
	Request    CompilerReplayRequest `json:"request"`
	Resolution JobResolution         `json:"resolution"`
}

type CompilerReplay struct {
	SchemaVersion       int                        `json:"schema_version"`
	ProtocolVersion     int                        `json:"protocol_version"`
	Kind                string                     `json:"kind"`
	SourceVerified      bool                       `json:"source_verified"`
	ResearchResults     bool                       `json:"research_results"`
	ExecutionAuthorized bool                       `json:"execution_authorized"`
	Plan                Plan                       `json:"plan"`
	Schedule            BatchSchedule              `json:"schedule"`
	Resolutions         []CompilerReplayResolution `json:"resolutions"`
}

// ReproduceBatch is a pure compiler check. It regenerates the complete plan,
// selected schedule and requested resolutions using the production compiler.
// Its output cannot attest the source or executable that performed this call.
func ReproduceBatch(inputFile []byte, expected BatchSchedule, requests []CompilerReplayRequest, registration *VerifiedRegistration) (CompilerReplay, error) {
	fail := func(err error) (CompilerReplay, error) { return CompilerReplay{}, errors.Join(ErrBatchPlan, err) }
	if len(inputFile) == 0 || len(inputFile) > MaxCompilerReplayInputBytes || !utf8.Valid(inputFile) || len(requests) > MaxCompilerReplayRequests {
		return fail(nil)
	}
	value, err := strictJSON(inputFile)
	if err != nil || schemas.Validate("batch-inputs", value) != nil {
		return fail(err)
	}
	var captured preparedBatchInputs
	var plan Plan
	if err := contracts.DecodeStrict(inputFile, &captured); err != nil {
		return fail(err)
	}
	if err := contracts.DecodeStrict([]byte(captured.PlanJSON), &plan); err != nil {
		return fail(err)
	}
	options := PlanOptions{PrimaryBlocks: plan.PrimaryBlocks, WarmupSeconds: plan.WarmupSeconds,
		DrainSeconds: plan.DrainSeconds, CooldownSeconds: plan.CooldownSeconds, OrderSeed: plan.OrderSeed, E09Rates: plan.E09Rates}
	switch plan.Kind {
	case "protocol2_budget_plan":
		if registration != nil || captured.Registration != nil {
			return fail(nil)
		}
		options.Mode = Budget
	case "protocol2_registered_plan":
		if registration == nil || captured.Registration == nil ||
			captured.Registration.RegistrationJSON != registration.registrationJSON ||
			!reflect.DeepEqual(captured.Registration.PilotSelectionJSON, registration.pilotSelectionJSON) {
			return fail(nil)
		}
		options = registration.Options()
	default:
		return fail(nil)
	}
	regenerated, err := BuildPlan(options)
	if err != nil || !reflect.DeepEqual(plan, regenerated) {
		return fail(err)
	}
	templates := map[string]Config{}
	for profile, raw := range captured.Templates {
		config, err := DecodeConfig([]byte(raw), ".json")
		if err != nil {
			return fail(err)
		}
		templates[profile] = config
	}
	selected := make([]BatchSelection, len(expected.Blocks))
	for i, block := range expected.Blocks {
		selected[i] = block.Selection
	}
	prepared, err := NewPreparedBatch(options, templates, selected, expected.Limits)
	if err != nil {
		return fail(err)
	}
	actual := prepared.Schedule()
	sum := sha256.Sum256(inputFile)
	if !reflect.DeepEqual(actual, expected) || int64(len(inputFile)) != actual.InputsBytes || hex.EncodeToString(sum[:]) != actual.InputsSHA256 ||
		len(requests) > actual.WorstRunAttempts {
		return fail(nil)
	}
	result := CompilerReplay{SchemaVersion: 1, ProtocolVersion: 2, Kind: "protocol2_compiler_replay", Plan: regenerated,
		Schedule: actual, Resolutions: make([]CompilerReplayResolution, 0, len(requests))}
	identities := map[string]bool{}
	counts := map[[2]int]int{}
	for _, request := range requests {
		key := [2]int{request.BlockIndex, request.JobIndex}
		if !validControlID(request.RunID) || identities[request.RunID] || counts[key] >= batchMaxAttempts {
			return fail(nil)
		}
		resolution, err := prepared.Resolve(request.BlockIndex, request.JobIndex, request.RunID)
		if err != nil {
			return fail(err)
		}
		identities[request.RunID], counts[key] = true, counts[key]+1
		result.Resolutions = append(result.Resolutions, CompilerReplayResolution{request, resolution})
	}
	return result, nil
}
