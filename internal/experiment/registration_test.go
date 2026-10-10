package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestBudgetE09RatesAndZeroPhases(t *testing.T) {
	rates := []float64{.65, .85, 1.05}
	p, err := BuildPlan(PlanOptions{PrimaryBlocks: 10, E09Rates: rates})
	if err != nil || p.Kind != "protocol2_budget_plan" || !p.Preliminary || p.PhaseSeconds != 0 || p.WorkloadRuns != 468 {
		t.Fatal("preliminary budget", p.Kind, p.WorkloadRuns, err)
	}
	counts := map[float64]int{}
	for _, job := range p.Jobs {
		if job.Scenario == "E09" {
			counts[*job.E09Alpha]++
		}
	}
	if !reflect.DeepEqual(counts, map[float64]int{.65: 15, .85: 15, 1.05: 15}) {
		t.Fatal("E09 override ignored", counts)
	}
	rates[0] = .01
	if p.E09Rates[0] != .65 {
		t.Fatal("caller changed plan rates")
	}
	for _, invalid := range [][]float64{{}, {.8, 1}, {.8, 1, 1, 1.2}, {0, 1, 1.2}, {.8, .8, 1.2}, {1.2, 1, .8}, {.8, math.NaN(), 1.2}, {.8, 1, math.Inf(1)}} {
		if _, err := BuildPlan(PlanOptions{PrimaryBlocks: 10, E09Rates: invalid}); err == nil {
			t.Fatal("invalid rates accepted", invalid)
		}
	}
}

func writeRegistrationFixture(t *testing.T, pilot bool) (string, map[string]any) {
	t.Helper()
	dir := t.TempDir()
	config := map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "protocol2_plan_registration",
		"primary_blocks": 10, "warmup_seconds": 90, "drain_seconds": 5, "cooldown_seconds": 30,
		"schedule_order_seed": 300000, "e09_rates": []float64{.8, 1, 1.2}, "e09_source": nil}
	if pilot {
		rates := []float64{.65, .85, 1.05}
		// These bytes are explicitly synthetic; hash validation is not pilot science.
		raw := []byte("synthetic_test_fixture; research_results:false\n")
		if err := os.WriteFile(filepath.Join(dir, "raw.jsonl"), raw, 0600); err != nil {
			t.Fatal(err)
		}
		record := map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "e09_pilot_selection",
			"pilot_block_ids": []int{1001, 1002, 1003}, "e09_rates": rates,
			"inputs": []map[string]any{{"path": "raw.jsonl", "sha256": digest(raw)}}}
		data, _ := json.Marshal(record)
		if err := os.WriteFile(filepath.Join(dir, "selection.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
		config["e09_rates"] = rates
		config["e09_source"] = map[string]any{"path": "selection.json", "sha256": digest(data)}
	}
	path := filepath.Join(dir, "registration.json")
	writeConfigFixture(t, path, config)
	return path, config
}

func digest(data []byte) string {
	h := sha256.Sum256(data)
	return hex.EncodeToString(h[:])
}
func writeConfigFixture(t *testing.T, path string, config map[string]any) {
	t.Helper()
	data, err := json.Marshal(config)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestRegisteredPlanChecksPhasesRatesAndProvenance(t *testing.T) {
	for _, pilot := range []bool{false, true} {
		path, _ := writeRegistrationFixture(t, pilot)
		verified, err := LoadRegistration(path)
		if err != nil {
			t.Fatal(err)
		}
		options := verified.Options()
		p, err := BuildPlan(options)
		if err != nil || p.Kind != "protocol2_registered_plan" || p.Preliminary || p.WorkloadRuns != 468 || p.WorkloadBudgetSeconds != 208200 || p.RegistrationSHA256 == "" {
			t.Fatal("registered plan", p.Kind, err)
		}
		if pilot && p.E09Source == nil {
			t.Fatal("pilot provenance lost")
		}
		data, err := os.ReadFile(path)
		if err != nil || p.RegistrationSHA256 != digest(data) {
			t.Fatal("registration bytes hash changed", err)
		}
		for _, field := range []string{"warmup", "drain", "cooldown", "n", "seed", "rates"} {
			changed := verified.Options()
			switch field {
			case "warmup":
				changed.WarmupSeconds = 0
			case "drain":
				changed.DrainSeconds = 0
			case "cooldown":
				changed.CooldownSeconds = 0
			case "n":
				changed.PrimaryBlocks = 20
			case "seed":
				changed.OrderSeed++
			case "rates":
				changed.E09Rates[0] = .1
			}
			if _, err := BuildPlan(changed); err == nil {
				t.Fatal("frozen mismatch accepted", field)
			}
		}
		if _, err := BuildPlan(verified.Options()); err != nil {
			t.Fatal("caller mutated verified registration", err)
		}
	}
	if _, err := BuildPlan(PlanOptions{PrimaryBlocks: 10, Mode: Registered}); err == nil {
		t.Fatal("registered flag without verified source accepted")
	}
}

func TestRegisteredExtendedWarmupAndTwentyBlocks(t *testing.T) {
	path, config := writeRegistrationFixture(t, false)
	config["primary_blocks"], config["warmup_seconds"] = 20, 180
	writeConfigFixture(t, path, config)
	verified, err := LoadRegistration(path)
	if err != nil {
		t.Fatal(err)
	}
	p, err := BuildPlan(verified.Options())
	if err != nil || p.WorkloadRuns != 738 || p.WorkloadBudgetSeconds != 392370 {
		t.Fatal("extended registered budget", err, p.WorkloadBudgetSeconds)
	}
}

func TestRegistrationRejectsInvalidOrTamperedEvidence(t *testing.T) {
	for _, change := range []string{"warmup", "drain", "cooldown", "unknown", "missing", "missing_seed", "missing_nullable", "rates_without_source", "missing_source", "source_hash", "raw_hash", "escape", "drive", "dot_segments", "source_rates", "source_blocks", "empty_inputs", "nested_missing", "nested_case", "duplicate", "null", "oversize"} {
		t.Run(change, func(t *testing.T) {
			path, config := writeRegistrationFixture(t, true)
			dir := filepath.Dir(path)
			source := config["e09_source"].(map[string]any)
			switch change {
			case "warmup":
				config["warmup_seconds"] = 0
			case "drain":
				config["drain_seconds"] = 0
			case "cooldown":
				config["cooldown_seconds"] = 0
			case "unknown":
				config["oops"] = true
			case "missing":
				delete(config, "drain_seconds")
			case "missing_seed":
				delete(config, "schedule_order_seed")
			case "missing_nullable":
				delete(config, "e09_source")
			case "rates_without_source":
				config["e09_source"] = nil
			case "missing_source":
				source["path"] = "missing.json"
			case "source_hash":
				source["sha256"] = digest([]byte("different"))
			case "raw_hash":
				os.WriteFile(filepath.Join(dir, "raw.jsonl"), []byte("changed"), 0600)
			case "escape":
				source["path"] = "../selection.json"
			case "drive":
				source["path"] = "C:/selection.json"
			case "dot_segments":
				source["path"] = "foo/../selection.json"
			case "source_rates", "source_blocks", "empty_inputs", "nested_missing", "nested_case":
				data, _ := os.ReadFile(filepath.Join(dir, "selection.json"))
				var record map[string]any
				json.Unmarshal(data, &record)
				switch change {
				case "source_rates":
					record["e09_rates"] = []float64{.8, 1, 1.2}
				case "source_blocks":
					record["pilot_block_ids"] = []int{2001, 2002, 2003}
				case "empty_inputs":
					record["inputs"] = []any{}
				case "nested_missing":
					delete(record["inputs"].([]any)[0].(map[string]any), "sha256")
				case "nested_case":
					input := record["inputs"].([]any)[0].(map[string]any)
					input["PATH"] = input["path"]
					delete(input, "path")
				}
				writeConfigFixture(t, filepath.Join(dir, "selection.json"), record)
				data, _ = os.ReadFile(filepath.Join(dir, "selection.json"))
				source["sha256"] = digest(data)
			}
			writeConfigFixture(t, path, config)
			if change == "duplicate" {
				os.WriteFile(path, []byte(`{"schema_version":1,"schema_version":1}`), 0600)
			}
			if change == "null" {
				os.WriteFile(path, []byte("null"), 0600)
			}
			if change == "oversize" {
				os.WriteFile(path, make([]byte, 65537), 0600)
			}
			if _, err := LoadRegistration(path); err == nil {
				t.Fatal("invalid registration accepted", change)
			}
		})
	}
}

func TestRegistrationRejectsSymlinkEscape(t *testing.T) {
	path, config := writeRegistrationFixture(t, true)
	dir := filepath.Dir(path)
	data, err := os.ReadFile(filepath.Join(dir, "selection.json"))
	if err != nil {
		t.Fatal(err)
	}
	outside := filepath.Join(t.TempDir(), "outside.json")
	if err := os.WriteFile(outside, data, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(dir, "link.json")); err != nil {
		t.Skipf("symlink permission unavailable: %v", err)
	}
	config["e09_source"].(map[string]any)["path"] = "link.json"
	writeConfigFixture(t, path, config)
	if _, err := LoadRegistration(path); err == nil {
		t.Fatal("symlink escape accepted")
	}
}
