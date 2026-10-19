package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func replayCLIFiles(t *testing.T) (string, string, string) {
	t.Helper()
	configPath, limitsPath := batchCLIFiles(t)
	config, err := experiment.LoadConfig(configPath)
	if err != nil {
		t.Fatal(err)
	}
	var limits experiment.BatchLimits
	raw, _ := os.ReadFile(limitsPath)
	_ = json.Unmarshal(raw, &limits)
	options := experiment.PlanOptions{PrimaryBlocks: 10, WarmupSeconds: 90, DrainSeconds: 5, CooldownSeconds: 30, OrderSeed: 300000}
	plan, _ := experiment.BuildPlan(options)
	prepared, err := experiment.NewPreparedBatch(options, map[string]experiment.Config{"delay": config}, []experiment.BatchSelection{{CellKey: "delay/E01", Block: 2006}}, limits)
	if err != nil {
		t.Fatal(err)
	}
	planJSON, _ := json.Marshal(plan)
	templateJSON, _ := json.Marshal(config)
	// Fixture preserves the versioned encoder order of the real input file;
	// cross-language tests separately use files emitted by the Go executor.
	capture := struct {
		SchemaVersion   int               `json:"schema_version"`
		ProtocolVersion int               `json:"protocol_version"`
		Kind            string            `json:"kind"`
		ResearchResults bool              `json:"research_results"`
		PlanJSON        string            `json:"plan_json"`
		Templates       map[string]string `json:"templates"`
		Registration    any               `json:"registration"`
	}{1, 2, "protocol2_prepared_inputs", false, string(planJSON), map[string]string{"delay": string(templateJSON)}, nil}
	root := t.TempDir()
	write := func(name string, value any) string {
		raw, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		path := filepath.Join(root, name)
		if err := os.WriteFile(path, append(raw, '\n'), 0600); err != nil {
			t.Fatal(err)
		}
		return path
	}
	return write("inputs.json", capture), write("schedule.json", prepared.Schedule()),
		write("requests.json", []experiment.CompilerReplayRequest{{BlockIndex: 0, JobIndex: 0, RunID: "cli_replay"}})
}

func TestCompilerReplayCLI(t *testing.T) {
	inputs, schedule, requests := replayCLIFiles(t)
	args := []string{"reproduce-batch", "--inputs", inputs, "--schedule", schedule, "--requests", requests}
	var output bytes.Buffer
	if err := run(args, &output); err != nil {
		t.Fatal(err)
	}
	var result experiment.CompilerReplay
	if err := json.Unmarshal(output.Bytes(), &result); err != nil || result.Kind != "protocol2_compiler_replay" || result.Plan.WorkloadRuns != 468 ||
		len(result.Resolutions) != 1 || result.Resolutions[0].Resolution.LoadPlan.RunID != "cli_replay" || result.SourceVerified || result.ResearchResults {
		t.Fatal(result.Kind, err)
	}
	if err := os.WriteFile(requests, []byte("[]"), 0600); err != nil {
		t.Fatal(err)
	}
	output.Reset()
	if err := run(args, &output); err != nil {
		t.Fatal("zero-dispatch CLI", err)
	}
}

func TestCompilerReplayCLIFailsBeforeResult(t *testing.T) {
	for _, mutation := range []string{"unknown_request", "missing_index", "null_requests", "duplicate_key", "input_unknown", "positional", "root_without_registration", "budget_registration"} {
		t.Run(mutation, func(t *testing.T) {
			inputs, schedule, requests := replayCLIFiles(t)
			args := []string{"reproduce-batch", "--inputs", inputs, "--schedule", schedule, "--requests", requests}
			var path, value string
			switch mutation {
			case "unknown_request":
				path, value = requests, `[{"block_index":0,"job_index":0,"run_id":"r","extra":true}]`
			case "missing_index":
				path, value = requests, `[{"job_index":0,"run_id":"r"}]`
			case "null_requests":
				path, value = requests, `null`
			case "duplicate_key":
				path, value = requests, `[{"block_index":0,"block_index":0,"job_index":0,"run_id":"r"}]`
			case "input_unknown":
				path, value = inputs, `{"unknown":true}`
			case "positional":
				args = append(args, "unexpected")
			case "root_without_registration":
				args = append(args, "--registration-evidence-root", t.TempDir())
			case "budget_registration":
				args = append(args, "--registration", inputs)
			}
			if path != "" {
				if err := os.WriteFile(path, []byte(value), 0600); err != nil {
					t.Fatal(err)
				}
			}
			var output bytes.Buffer
			if err := run(args, &output); err == nil || output.Len() != 0 {
				t.Fatal("invalid replay produced output", err, output.Len())
			}
		})
	}
}
