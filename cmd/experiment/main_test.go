package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func TestConfigCLIValidationAndResolution(t *testing.T) {
	path := "../../tests/fixtures/contracts/config-valid.json"
	for _, args := range [][]string{{"validate", "--config", path}, {"resolve", "--config", path, "--run-id", "synthetic_cli", "--endpoint", "http://router:8080/v1/work"}} {
		var out bytes.Buffer
		if err := run(args, &out); err != nil {
			t.Fatal(args, err)
		}
		var doc map[string]any
		if err := json.Unmarshal(out.Bytes(), &doc); err != nil || doc["research_results"] != false {
			t.Fatal("machine readable output", out.String(), err)
		}
	}
	for _, args := range [][]string{{"validate"}, {"validate", "--config", path, "extra"}, {"resolve", "--config", path}, {"resolve", "--config", path, "--run-id", "x", "--endpoint", "http://router/v1/work", "--drain-seconds", "0"}} {
		if err := run(args, &bytes.Buffer{}); err == nil {
			t.Fatal("invalid CLI accepted", args)
		}
	}
}

func TestCanonicalJobCLI(t *testing.T) {
	args := []string{"resolve-job", "--config", "../../tests/fixtures/contracts/config-valid.json", "--plan-key", "delay/E07/2001/p2c_dae/default", "--run-id", "synthetic_cli", "--endpoint", "http://router:8080/v1/work"}
	var out bytes.Buffer
	if err := run(args, &out); err != nil {
		t.Fatal(err)
	}
	var got experiment.JobResolution
	if err := json.Unmarshal(out.Bytes(), &got); err != nil || got.Kind != "protocol2_job_resolution" || got.Config.InitialStates[3].State.ServiceMultiplier != 5 || got.ResearchResults || got.H2Eligible {
		t.Fatal("canonical CLI", err, out.String())
	}
	for _, extra := range [][]string{{"--mode", "unknown"}, {"--mode", "registered"}, {"--drain-seconds", "0"}, {"--plan-key", "delay/E06a/2001/p2c_dae/default"}, {"unexpected"}} {
		if err := run(append(append([]string{}, args...), extra...), &bytes.Buffer{}); err == nil {
			t.Fatal("invalid canonical CLI", extra)
		}
	}
	registered := append(append([]string{}, args...), "--mode", "registered", "--registration", "../../tests/fixtures/contracts/registration-synthetic.json")
	if err := run(registered, &bytes.Buffer{}); err != nil {
		t.Fatal(err)
	}
	for _, flag := range []string{"--warmup-seconds=90", "--primary-blocks=10", "--order-seed=300000", "--e09-rates=0.8,1,1.2"} {
		if err := run(append(append([]string{}, registered...), flag), &bytes.Buffer{}); err == nil {
			t.Fatal("budget override allowed in registered job", flag)
		}
	}
}

func TestPlanCLIBudgetRatesAndModes(t *testing.T) {
	var out bytes.Buffer
	if err := run([]string{"plan", "--e09-rates", "0.65,0.85,1.05", "--warmup-seconds", "0"}, &out); err != nil {
		t.Fatal(err)
	}
	var p experiment.Plan
	if err := json.Unmarshal(out.Bytes(), &p); err != nil || !p.Preliminary || p.E09Rates[0] != .65 {
		t.Fatal("budget overrides", err)
	}
	for _, args := range [][]string{{"plan", "--mode", "registered"}, {"plan", "--e09-rates", "0.8,0.8,1"}, {"plan", "--mode", "other"}, {"plan", "--registration", "missing.json"}} {
		if err := run(args, &bytes.Buffer{}); err == nil {
			t.Fatal("invalid mode accepted", args)
		}
	}
}

func TestPlanCLIBudgetCounts(t *testing.T) {
	for _, n := range []string{"10", "20"} {
		var out bytes.Buffer
		if err := run([]string{"plan", "--primary-blocks", n}, &out); err != nil {
			t.Fatal(err)
		}
		var p experiment.Plan
		if err := json.Unmarshal(out.Bytes(), &p); err != nil {
			t.Fatal(err)
		}
		want := 468
		if n == "20" {
			want = 738
		}
		if p.WorkloadRuns != want || p.Kind != "protocol2_budget_plan" || len(p.Jobs) != want || p.OrderSeed != 300000 {
			t.Fatal(p.WorkloadRuns, p.Kind, p.OrderSeed)
		}
	}
}

func TestPlanCLIRegisteredFileAndConflictingFlags(t *testing.T) {
	data, err := os.ReadFile("../../tests/fixtures/contracts/registration-synthetic.json")
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "registration.json")
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	args := []string{"plan", "--mode", "registered", "--registration", path}
	var out bytes.Buffer
	if err := run(args, &out); err != nil {
		t.Fatal(err)
	}
	var p experiment.Plan
	if err := json.Unmarshal(out.Bytes(), &p); err != nil || p.Preliminary || p.Kind != "protocol2_registered_plan" || p.RegistrationSHA256 == "" {
		t.Fatal("registered CLI", err)
	}
	for _, flag := range []string{"--warmup-seconds=0", "--drain-seconds=0", "--cooldown-seconds=0", "--primary-blocks=10", "--order-seed=300000", "--e09-rates=0.8,1,1.2"} {
		if err := run(append(append([]string{}, args...), flag), &bytes.Buffer{}); err == nil {
			t.Fatal("budget flag accepted in registered mode", flag)
		}
	}
}

func TestPlanCLIRejectsUnregisteredOrUnimplementedExecution(t *testing.T) {
	for _, args := range [][]string{nil, {"run"}, {"plan", "--primary-blocks", "5"}, {"plan", "--warmup-seconds", "-1"}, {"plan", "extra"}, {"plan", "--unknown"}} {
		if err := run(args, &bytes.Buffer{}); err == nil {
			t.Fatal("invalid CLI accepted", args)
		}
	}
	var out bytes.Buffer
	if err := run([]string{"--version"}, &out); err != nil || !strings.Contains(out.String(), "protocol=2 schema=1") {
		t.Fatal(out.String(), err)
	}
}
