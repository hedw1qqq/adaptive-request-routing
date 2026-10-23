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

func TestNativeRunCLIValidatesPurposeAndPreservesFailureReceipt(t *testing.T) {
	c, err := experiment.LoadConfig("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	r, err := experiment.ResolveLoad(c, experiment.ResolveOptions{RunID: "synthetic_cli", Endpoint: "http://127.0.0.1:1/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	resolution := filepath.Join(dir, "resolution.json")
	raw, _ := json.Marshal(r)
	if err := os.WriteFile(resolution, raw, 0600); err != nil {
		t.Fatal(err)
	}
	targets := filepath.Join(dir, "targets.json")
	if err := os.WriteFile(targets, []byte(`[{"id":"replica-1","origin":"http://127.0.0.1:1"},{"id":"replica-2","origin":"http://127.0.0.1:2"},{"id":"replica-3","origin":"http://127.0.0.1:3"},{"id":"replica-4","origin":"http://127.0.0.1:4"}]`), 0600); err != nil {
		t.Fatal(err)
	}
	outputDir := filepath.Join(dir, "run")
	args := []string{"run-native", "--resolution", resolution, "--admin-targets", targets, "--output", outputDir, "--k6", os.Args[0], "--script", "../../load/workload.mjs", "--purpose", "functional", "--timeout", "10s"}
	var output bytes.Buffer
	if err := run(args, &output); err == nil {
		t.Fatal("unreachable admin accepted")
	}
	var receipt experiment.ExecutionReceipt
	if json.Unmarshal(output.Bytes(), &receipt) != nil || receipt.Status != "invalid" || receipt.ResearchResults {
		t.Fatal("CLI did not retain failure receipt", output.String())
	}
	if _, err := os.Stat(filepath.Join(outputDir, "execution-receipt.json")); err != nil {
		t.Fatal(err)
	}
	for _, extra := range [][]string{{"--purpose", "main"}, {"--timeout", "0s"}, {"--timeout", "20m"}, {"--artifact-budget-bytes", "1"}, {"--monotonic-k6", "missing-sdk"}, {"extra"}} {
		newOutput := filepath.Join(t.TempDir(), "invalid-run")
		candidate := append(append([]string{}, args...), "--output", newOutput)
		if err := run(append(candidate, extra...), &bytes.Buffer{}); err == nil {
			t.Fatal("invalid execution accepted", extra)
		}
		if _, err := os.Stat(newOutput); !os.IsNotExist(err) {
			t.Fatal("invalid arguments produced artifacts", extra, err)
		}
	}
	validTargets, err := os.ReadFile(targets)
	if err != nil {
		t.Fatal(err)
	}
	for _, alias := range []string{"ID", "ORIGIN"} {
		newOutput := filepath.Join(t.TempDir(), "invalid-run")
		malformed := strings.Replace(string(validTargets), `"`+strings.ToLower(alias)+`":`, `"`+alias+`":`, 1)
		if err := os.WriteFile(targets, []byte(malformed), 0600); err != nil {
			t.Fatal(err)
		}
		candidate := append(append([]string{}, args...), "--output", newOutput)
		if err := run(candidate, &bytes.Buffer{}); err == nil {
			t.Fatal("case alias accepted", alias)
		}
		if _, err := os.Stat(newOutput); !os.IsNotExist(err) {
			t.Fatal("invalid target fields reached artifact/command stage", alias, err)
		}
	}
}
