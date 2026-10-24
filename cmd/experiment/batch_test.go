package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func batchCLIFiles(t *testing.T) (string, string) {
	t.Helper()
	root := t.TempDir()
	limits := experiment.BatchLimits{RunTimeoutMS: 600000, CleanupTimeoutMS: 30000, PerRunArtifactBytes: 64 << 20, WallBudgetMS: 2 * 60 * 60 * 1000, ArtifactBudgetBytes: 1 << 30}
	raw, _ := json.Marshal(limits)
	path := filepath.Join(root, "limits.json")
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	config, err := filepath.Abs("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	return config, path
}

func fixtureResolutionFile(t *testing.T) string {
	t.Helper()
	c, err := experiment.LoadConfig("../../examples/functional-compose.json")
	if err != nil {
		t.Fatal(err)
	}
	r, err := experiment.ResolveLoad(c, experiment.ResolveOptions{RunID: "fixture_cli", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(r)
	path := filepath.Join(t.TempDir(), "resolution.json")
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestFunctionalBatchPlanCLISeparateKindAndRejectsMixedFlags(t *testing.T) {
	_, limits := batchCLIFiles(t)
	resolution := fixtureResolutionFile(t)
	args := []string{"batch-plan", "--limits", limits, "--fixture-resolution", resolution, "--fixture-resolution", resolution}
	var out bytes.Buffer
	if err := run(args, &out); err != nil {
		t.Fatal(err)
	}
	var schedule experiment.BatchSchedule
	_ = json.Unmarshal(out.Bytes(), &schedule)
	if schedule.Kind != "functional_fixture_batch_schedule" || schedule.Runs != 2 || len(schedule.Blocks[0].Jobs) != 0 {
		t.Fatal(schedule)
	}
	for _, extra := range [][]string{{"--select", "delay/E01:2006"}, {"--mode", "budget"}, {"--warmup-seconds", "1"}} {
		if err := run(append(append([]string{}, args...), extra...), &bytes.Buffer{}); err == nil {
			t.Fatal("mixed fixture/plan accepted", extra)
		}
	}
}

func TestBatchLimitsJSONStrictAndBounded(t *testing.T) {
	_, path := batchCLIFiles(t)
	valid, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, raw := range [][]byte{[]byte(`{"run_timeout_ms":1,"run_timeout_ms":2}`), []byte(strings.Replace(string(valid), "run_timeout_ms", "RUN_TIMEOUT_MS", 1)), append(append([]byte{}, valid...), []byte(" {}")...), []byte(strings.Repeat(" ", experiment.MaxConfigBytes+1))} {
		if err := os.WriteFile(path, raw, 0600); err != nil {
			t.Fatal(err)
		}
		var limits experiment.BatchLimits
		if err := readBatchJSON(path, &limits); err == nil {
			t.Fatal("malformed input accepted")
		}
	}
}

func TestRunBatchWallGuardRejectsBeforeOutput(t *testing.T) {
	_, limits := batchCLIFiles(t)
	resolution := fixtureResolutionFile(t)
	args := []string{"--limits", limits, "--fixture-resolution", resolution, "--fixture-resolution", resolution}
	var plan bytes.Buffer
	if err := run(append([]string{"batch-plan"}, args...), &plan); err != nil {
		t.Fatal(err)
	}
	expected := filepath.Join(t.TempDir(), "schedule.json")
	if err := os.WriteFile(expected, plan.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	for _, timeout := range []string{"1s", "3h"} {
		output := filepath.Join(t.TempDir(), "batch")
		opts := []string{"--expected-schedule", expected, "--output", output, "--batch-id", "fixture", "--purpose", "functional", "--context", "default", "--app-image", "sha256:" + strings.Repeat("1", 64), "--aux-cpus", "0", "--timeout", timeout}
		if err := run(append(append([]string{"run-batch"}, args...), opts...), &bytes.Buffer{}); err == nil {
			t.Fatal("invalid wall budget accepted")
		}
		if _, err := os.Stat(output); !os.IsNotExist(err) {
			t.Fatal("invalid budget created output")
		}
	}
}

func TestRunBatchSDKPreflightBeforeArtifacts(t *testing.T) {
	_, limits := batchCLIFiles(t)
	resolution := fixtureResolutionFile(t)
	base := []string{"--limits", limits, "--fixture-resolution", resolution, "--fixture-resolution", resolution}
	var schedule bytes.Buffer
	if err := run(append([]string{"batch-plan"}, base...), &schedule); err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	expected := filepath.Join(dir, "schedule.json")
	if err := os.WriteFile(expected, schedule.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	source, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	output := filepath.Join(dir, "batch")
	args := append(append([]string{"run-batch"}, base...), "--expected-schedule", expected, "--output", output,
		"--batch-id", "sdk_preflight", "--purpose", "functional", "--context", "default", "--source-root", source,
		"--app-image", "sha256:"+strings.Repeat("1", 64), "--aux-cpus", "0", "--timeout", "1h", "--monotonic-k6", filepath.Join(dir, "absent-sdk"))
	if err := run(args, &bytes.Buffer{}); !errors.Is(err, experiment.ErrMonotonicProducerReference) {
		t.Fatal("wrong preflight failure", err)
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatal("SDK preflight created artifacts")
	}
}

func TestBatchCLIValidatesEveryProjectionBeforeRuntime(t *testing.T) {
	_, limits := batchCLIFiles(t)
	path := fixtureResolutionFile(t)
	bad, err := experiment.LoadComposeResolutionFile(path)
	if err != nil {
		t.Fatal(err)
	}
	bad.Config.Replicas.Endpoints[0].URL = "http://external:8080"
	bad, err = experiment.ResolveLoad(bad.Config, experiment.ResolveOptions{RunID: bad.LoadPlan.RunID, Endpoint: bad.LoadPlan.Endpoint, WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(bad)
	foreign := filepath.Join(t.TempDir(), "foreign.json")
	if err := os.WriteFile(foreign, raw, 0600); err != nil {
		t.Fatal(err)
	}
	f := flag.NewFlagSet("probe", flag.ContinueOnError)
	p := addBatchFlags(f)
	if err := f.Parse([]string{"--limits", limits, "--fixture-resolution", path, "--fixture-resolution", foreign}); err != nil {
		t.Fatal(err)
	}
	b, err := p.prepare(f)
	if err != nil {
		t.Fatal(err)
	}
	o := batchProjectionOptions(t)
	if err := b.validateDeployment(o); err == nil {
		t.Fatal("second invalid config accepted by preflight")
	}
}

func batchProjectionOptions(t *testing.T) experiment.ComposeDeploymentOptions {
	t.Helper()
	source, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	images, err := loadComposeImages(filepath.Join(source, "infra", "images.lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	return experiment.ComposeDeploymentOptions{Project: "arr-run-000000000000", Directory: filepath.Join(t.TempDir(), "preflight"), SourceRoot: source, AppImage: "sha256:" + strings.Repeat("1", 64), Images: images, AuxiliaryResources: experiment.ResourceConfig{CPUs: "0", MemoryMB: 512, GOMAXPROCS: 1}, AppUID: 65532, AppGID: 65532, Lifetime: 10 * time.Minute}
}

func TestBatchCLIPreflightRejectsInsufficientReceiptReserve(t *testing.T) {
	_, limits := batchCLIFiles(t)
	path := fixtureResolutionFile(t)
	r, err := experiment.LoadComposeResolutionFile(path)
	if err != nil {
		t.Fatal(err)
	}
	r.Config.Replicas.Count = 128
	r.Config.Replicas.Endpoints = []experiment.ReplicaEndpoint{}
	r.Config.InitialStates = []experiment.InitialState{}
	for i := 1; i <= 128; i++ {
		id := fmt.Sprintf("replica-%d", i)
		r.Config.Replicas.Endpoints = append(r.Config.Replicas.Endpoints, experiment.ReplicaEndpoint{ID: id, URL: "http://" + id + ":8080"})
		r.Config.InitialStates = append(r.Config.InitialStates, experiment.InitialState{ReplicaID: id, State: experiment.FaultState{ServiceMultiplier: 1, Available: true}})
	}
	r, err = experiment.ResolveLoad(r.Config, experiment.ResolveOptions{RunID: r.LoadPlan.RunID, Endpoint: r.LoadPlan.Endpoint, WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(r)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	var l experiment.BatchLimits
	if err := readBatchJSON(limits, &l); err != nil {
		t.Fatal(err)
	}
	l.PerRunArtifactBytes = 64 << 10
	raw, _ = json.Marshal(l)
	if err := os.WriteFile(limits, raw, 0600); err != nil {
		t.Fatal(err)
	}
	f := flag.NewFlagSet("probe", flag.ContinueOnError)
	p := addBatchFlags(f)
	if err := f.Parse([]string{"--limits", limits, "--fixture-resolution", path}); err != nil {
		t.Fatal(err)
	}
	b, err := p.prepare(f)
	if err != nil {
		t.Fatal(err)
	}
	if err := b.validateDeployment(batchProjectionOptions(t)); err == nil {
		t.Fatal("insufficient dynamic reserve accepted")
	}
}

func TestBatchPlanCLISelectsWholeCanonicalGroup(t *testing.T) {
	config, limits := batchCLIFiles(t)
	var output bytes.Buffer
	err := run([]string{"batch-plan", "--delay-config", config, "--select", "delay/E01:2006", "--limits", limits}, &output)
	if err != nil {
		t.Fatal(err, output.String())
	}
	var schedule experiment.BatchSchedule
	if err := json.Unmarshal(output.Bytes(), &schedule); err != nil {
		t.Fatal(err)
	}
	if schedule.Kind != "protocol2_batch_schedule" || len(schedule.Blocks) != 1 || schedule.Runs != 4 || schedule.ExecutionAuthorized || schedule.ResearchResults {
		t.Fatal(schedule)
	}
	found := false
	for _, j := range schedule.Blocks[0].Jobs {
		if string(j.Variant) == "no_age" {
			found = true
		}
	}
	if !found {
		t.Fatal("matched no_age omitted")
	}
}

func TestRunBatchRejectsExpectedScheduleMismatchBeforeArtifacts(t *testing.T) {
	config, limits := batchCLIFiles(t)
	args := []string{"--delay-config", config, "--select", "delay/E01:2006", "--limits", limits}
	var planned bytes.Buffer
	if err := run(append([]string{"batch-plan"}, args...), &planned); err != nil {
		t.Fatal(err)
	}
	var schedule experiment.BatchSchedule
	_ = json.Unmarshal(planned.Bytes(), &schedule)
	schedule.Blocks[0].Jobs[0].Position = 999
	raw, _ := json.Marshal(schedule)
	expected := filepath.Join(t.TempDir(), "expected.json")
	_ = os.WriteFile(expected, raw, 0600)
	output := filepath.Join(t.TempDir(), "new-batch")
	options := []string{"--expected-schedule", expected, "--output", output, "--batch-id", "synthetic_cli", "--purpose", "functional", "--timeout", "2h", "--context", "default", "--app-image", "sha256:" + strings.Repeat("1", 64), "--aux-cpus", "0"}
	if err := run(append(append([]string{"run-batch"}, args...), options...), &bytes.Buffer{}); err == nil || !strings.Contains(err.Error(), "rebuilt batch differs") {
		t.Fatal("changed schedule accepted")
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatal("mismatch created output", err)
	}
}

func TestRunBatchInvalidContextBeforeArtifacts(t *testing.T) {
	sourceRoot, rootErr := filepath.Abs("../..")
	if rootErr != nil {
		t.Fatal(rootErr)
	}
	config, limits := batchCLIFiles(t)
	args := []string{"--delay-config", config, "--select", "delay/E01:2006", "--limits", limits}
	var planned bytes.Buffer
	if err := run(append([]string{"batch-plan"}, args...), &planned); err != nil {
		t.Fatal(err)
	}
	expected := filepath.Join(t.TempDir(), "expected.json")
	if err := os.WriteFile(expected, planned.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	output := filepath.Join(t.TempDir(), "new-batch")
	options := []string{"--source-root", sourceRoot, "--expected-schedule", expected, "--output", output, "--batch-id", "synthetic_cli", "--purpose", "functional", "--timeout", "2h", "--context", "bad context", "--app-image", "sha256:" + strings.Repeat("1", 64), "--aux-cpus", "0"}
	if err := run(append(append([]string{"run-batch"}, args...), options...), &bytes.Buffer{}); err == nil {
		t.Fatal("invalid context accepted")
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatal("invalid static options created output", err)
	}
}
