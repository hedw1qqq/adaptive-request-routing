package experiment

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func replayInput(b *PreparedBatch) []byte {
	return append(b.batchInputsJSON(), '\n')
}

func TestReproduceBatchFullPlanScheduleAndResolutions(t *testing.T) {
	b := runtimeBatchFixture(t)
	requests := []CompilerReplayRequest{{0, 0, "replay_1"}, {0, 1, "replay_2"}, {0, 0, "replay_3"}}
	input, schedule := replayInput(b), b.Schedule()
	before, _ := json.Marshal(schedule)
	result, err := ReproduceBatch(input, schedule, requests, nil)
	if err != nil || result.Plan.WorkloadRuns != 468 || result.SourceVerified || result.ResearchResults || result.ExecutionAuthorized {
		t.Fatal(result.Kind, result.Plan.WorkloadRuns, err)
	}
	if !reflect.DeepEqual(result.Schedule, schedule) || len(result.Resolutions) != 3 {
		t.Fatal("schedule/request identity lost")
	}
	for i, request := range requests {
		want, err := b.Resolve(request.BlockIndex, request.JobIndex, request.RunID)
		if err != nil || !reflect.DeepEqual(result.Resolutions[i].Resolution, want) || result.Resolutions[i].Request != request {
			t.Fatal("resolution mismatch", i, err)
		}
	}
	again, err := ReproduceBatch(input, schedule, requests, nil)
	if err != nil || !reflect.DeepEqual(result, again) {
		t.Fatal("replay is not deterministic", err)
	}
	result.Schedule.Blocks[0].Jobs[0].PlanKey = "mutated"
	result.Resolutions[0].Resolution.Config.Arrivals.ReferenceCapacityRPS = 1
	after, _ := json.Marshal(schedule)
	if string(before) != string(after) || !reflect.DeepEqual(input, replayInput(b)) {
		t.Fatal("replay mutated caller/snapshot")
	}
	zero, err := ReproduceBatch(input, schedule, []CompilerReplayRequest{}, nil)
	if err != nil || zero.Resolutions == nil || len(zero.Resolutions) != 0 {
		t.Fatal("zero-dispatch replay lost", err)
	}
}

func TestReproduceBatchExactRegistrationAndExternalEvidence(t *testing.T) {
	for _, pilot := range []bool{false, true} {
		path, _ := writeRegistrationFixture(t, pilot)
		raw, _ := os.ReadFile(path)
		captured := filepath.Join(t.TempDir(), "captured.json")
		if err := os.WriteFile(captured, raw, 0600); err != nil {
			t.Fatal(err)
		}
		registration, err := LoadRegistrationWithEvidence(captured, filepath.Dir(path))
		if err != nil {
			t.Fatal(pilot, err)
		}
		common := commonTemplate(t)
		common.Arrivals.ReferenceCapacityRPS = 1000.5
		b, err := NewPreparedBatch(registration.Options(), map[string]Config{"delay": common},
			[]BatchSelection{{CellKey: "delay/E01", Block: 2006}}, batchLimitsFixture())
		if err != nil {
			t.Fatal(err)
		}
		result, err := ReproduceBatch(replayInput(b), b.Schedule(), []CompilerReplayRequest{{0, 0, "registered_replay"}}, registration)
		if err != nil || result.Plan.Kind != "protocol2_registered_plan" || result.Resolutions[0].Resolution.Config.Arrivals.ReferenceCapacityRPS != 1000.5 {
			t.Fatal(pilot, err)
		}
		if _, err := ReproduceBatch(replayInput(b), b.Schedule(), nil, nil); !errors.Is(err, ErrBatchPlan) {
			t.Fatal("missing registration accepted", err)
		}
		if err := os.WriteFile(captured, append(raw, ' '), 0600); err != nil {
			t.Fatal(err)
		}
		foreign, err := LoadRegistrationWithEvidence(captured, filepath.Dir(path))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := ReproduceBatch(replayInput(b), b.Schedule(), nil, foreign); !errors.Is(err, ErrBatchPlan) {
			t.Fatal("different registration bytes accepted", err)
		}
		if pilot {
			if _, err := LoadRegistration(captured); err == nil {
				t.Fatal("legacy registration loader changed relative base")
			}
		}
	}
}

func TestReproduceBatchRejectsRehashedPlanAndScheduleDrift(t *testing.T) {
	for _, mutation := range []string{"plan", "schedule_order", "budget", "template_bytes", "descriptor", "unknown", "oversized"} {
		t.Run(mutation, func(t *testing.T) {
			b := runtimeBatchFixture(t)
			raw, schedule := replayInput(b), b.Schedule()
			var captured preparedBatchInputs
			_ = json.Unmarshal(raw, &captured)
			switch mutation {
			case "plan":
				var plan Plan
				_ = json.Unmarshal([]byte(captured.PlanJSON), &plan)
				plan.MeasurementSeconds++
				value, _ := json.Marshal(plan)
				captured.PlanJSON = string(value)
			case "schedule_order":
				schedule.Blocks[0].Jobs[0], schedule.Blocks[0].Jobs[1] = schedule.Blocks[0].Jobs[1], schedule.Blocks[0].Jobs[0]
			case "budget":
				schedule.MetadataReserveBytes++
			case "template_bytes":
				captured.Templates["delay"] += " "
				schedule.TemplateSHA256["delay"] = digest([]byte(captured.Templates["delay"]))
			case "descriptor":
				schedule.InputsSHA256 = "bad"
			case "unknown":
				raw = append([]byte(`{"unknown":true,`), raw[1:]...)
			case "oversized":
				raw = make([]byte, batchInputsMaxBytes+1)
			}
			if mutation == "plan" || mutation == "template_bytes" {
				value, _ := json.Marshal(captured)
				raw = append(value, '\n')
				schedule.InputsSHA256, schedule.InputsBytes = digest(raw), int64(len(raw))
			}
			if _, err := ReproduceBatch(raw, schedule, nil, nil); !errors.Is(err, ErrBatchPlan) {
				t.Fatal("invalid replay accepted", mutation, err)
			}
		})
	}
}

func TestReproduceBatchRejectsInvalidRequestIdentitiesAndCounts(t *testing.T) {
	b := runtimeBatchFixture(t)
	for _, requests := range [][]CompilerReplayRequest{
		{{-1, 0, "run1"}}, {{0, -1, "run1"}}, {{0, 99, "run1"}}, {{0, 0, ""}}, {{0, 0, "\xff"}},
		{{0, 0, "same"}, {0, 1, "same"}}, {{0, 0, "a"}, {0, 0, "b"}, {0, 0, "c"}},
		make([]CompilerReplayRequest, 1477),
	} {
		if _, err := ReproduceBatch(replayInput(b), b.Schedule(), requests, nil); !errors.Is(err, ErrBatchPlan) {
			t.Fatal("invalid requests accepted", err)
		}
	}
	path, _ := writeRegistrationFixture(t, false)
	registration, _ := LoadRegistration(path)
	if _, err := ReproduceBatch(replayInput(b), b.Schedule(), nil, registration); !errors.Is(err, ErrBatchPlan) {
		t.Fatal("budget replay accepted registration", err)
	}
}

func TestReproduceBatchMaximumProtocolPlanAndBothAttempts(t *testing.T) {
	options := canonicalOptions()
	options.PrimaryBlocks = 20
	plan, err := BuildPlan(options)
	if err != nil || len(plan.Jobs) != 738 {
		t.Fatal("full protocol plan", err)
	}
	seen := map[BatchSelection]bool{}
	selected := []BatchSelection{}
	for _, job := range plan.Jobs {
		selection := BatchSelection{CellKey: job.CellKey, Block: job.Block}
		if !seen[selection] {
			selected = append(selected, selection)
			seen[selection] = true
		}
	}
	delay := commonTemplate(t)
	cpu := commonTemplate(t)
	cpu.Workload.Profile, cpu.Workload.CPUIterations = "cpu", 100
	limits := batchLimitsFixture()
	limits.RunTimeoutMS, limits.WallBudgetMS, limits.ArtifactBudgetBytes = 900000, 90*86400000, 4<<30
	b, err := NewPreparedBatch(options, map[string]Config{"delay": delay, "cpu": cpu}, selected, limits)
	if err != nil {
		t.Fatal(err)
	}
	requests := make([]CompilerReplayRequest, 0, 1476)
	for bi, block := range b.Schedule().Blocks {
		for ji := range block.Jobs {
			for attempt := 1; attempt <= 2; attempt++ {
				requests = append(requests, CompilerReplayRequest{bi, ji, fmt.Sprintf("replay_%d_%d_%d", bi, ji, attempt)})
			}
		}
	}
	result, err := ReproduceBatch(replayInput(b), b.Schedule(), requests, nil)
	if err != nil || len(result.Resolutions) != 1476 || len(result.Plan.Jobs) != 738 {
		t.Fatal("full replay omitted jobs/attempts", len(result.Resolutions), err)
	}
	raw, err := json.Marshal(result)
	if err != nil || len(raw)+1 > MaxCompilerReplayOutputBytes {
		t.Fatal("maximum protocol response exceeds bound", len(raw), err)
	}
	t.Logf("synthetic compiler metadata only: %d jobs, %d resolutions, %d response bytes", len(plan.Jobs), len(requests), len(raw)+1)
}
