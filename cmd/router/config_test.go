package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func routerConfigInput(t *testing.T) (string, experiment.Config) {
	t.Helper()
	c, err := experiment.LoadConfig("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	c.Policy.TauFastMS, c.Policy.TauSlowMS, c.Policy.Beta = 123, 999, .9
	c.Seeds.Routing, c.Observations.Seed = ^uint64(0), 123456
	c.Resources.Router.GOMAXPROCS = 3
	c.Observations.PairTraceFraction = 0
	raw, _ := json.Marshal(c)
	path := filepath.Join(t.TempDir(), "config.json")
	if err = os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return path, c
}

func routerConfigArgs(path, health string) []string {
	a := []string{"--config", path, "--run-id", "config_run", "--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--health-file", health}
	for i, id := range []string{"replica-1", "replica-2", "replica-3", "replica-4"} {
		a = append(a, "--replica-admin", id+"=http://127.0.0.1:"+strconv.Itoa(i+1))
	}
	return a
}

func TestRouterConfigAppliesAndRestoresRuntime(t *testing.T) {
	path, c := routerConfigInput(t)
	previous := runtime.GOMAXPROCS(0)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	var out, logs bytes.Buffer
	if err := run(ctx, routerConfigArgs(path, filepath.Join(t.TempDir(), "health.jsonl")), &out, &logs); err != nil {
		t.Fatal(err, logs.String())
	}
	line := strings.Split(logs.String(), "\n")[0]
	var diag struct {
		GOMAXPROCS int                      `json:"gomaxprocs"`
		Startup    experiment.RouterStartup `json:"startup"`
	}
	if !strings.HasPrefix(line, "ARR_SERVICE_CONFIG ") || json.Unmarshal([]byte(strings.TrimPrefix(line, "ARR_SERVICE_CONFIG ")), &diag) != nil {
		t.Fatal(logs.String())
	}
	if diag.GOMAXPROCS != 3 || diag.Startup.Policy.DAE == nil || diag.Startup.Policy.DAE.Beta != .9 || diag.Startup.Policy.DAE.TauFast.Milliseconds() != 123 || diag.Startup.RoutingSeed != ^uint64(0) || diag.Startup.ObservationSeed != c.Observations.Seed || runtime.GOMAXPROCS(0) != previous || out.Len() != 0 {
		t.Fatal(diag, previous, runtime.GOMAXPROCS(0), out.String())
	}
}

func TestRouterConfigRejectsOverridesBeforeArtifacts(t *testing.T) {
	path, _ := routerConfigInput(t)
	for _, extra := range [][]string{{"--policy", "p2c_dae"}, {"--deadline", "2s"}, {"--raw-buffer", "65536"}, {"--trace-rate", "0"}, {"--routing-seed", "1"}, {"--replica", "replica-1=http://127.0.0.1:1"}, {"--version"}} {
		health := filepath.Join(t.TempDir(), "health.jsonl")
		a := append(routerConfigArgs(path, health), extra...)
		if err := run(context.Background(), a, io.Discard, io.Discard); err == nil {
			t.Fatal("override accepted", extra)
		}
		if _, err := os.Stat(health); !os.IsNotExist(err) {
			t.Fatal("invalid startup created artifact", err)
		}
	}
	for _, a := range [][]string{{"--config", path}, {"--config", ""}, {"--config", path, "--run-id", "x"}} {
		if err := run(context.Background(), a, io.Discard, io.Discard); err == nil {
			t.Fatal("missing identity/files accepted")
		}
	}
}

type failConfigDiagnostic struct{}

func (failConfigDiagnostic) Write([]byte) (int, error) { return 0, io.ErrClosedPipe }

func TestRouterConfigDiagnosticFailureDoesNotCreateFiles(t *testing.T) {
	path, _ := routerConfigInput(t)
	health := filepath.Join(t.TempDir(), "health.jsonl")
	if err := run(context.Background(), routerConfigArgs(path, health), io.Discard, failConfigDiagnostic{}); !errors.Is(err, io.ErrClosedPipe) {
		t.Fatal("diagnostic failure ignored")
	}
	if _, err := os.Stat(health); !os.IsNotExist(err) {
		t.Fatal("listened/created artifact after diagnostic failure", err)
	}
}

func TestRouterConfigNonzeroSamplingRequiresFileBeforeArtifacts(t *testing.T) {
	path, c := routerConfigInput(t)
	c.Observations.PairTraceFraction = .5
	raw, _ := json.Marshal(c)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	health := filepath.Join(t.TempDir(), "health.jsonl")
	if err := run(context.Background(), routerConfigArgs(path, health), io.Discard, io.Discard); err == nil {
		t.Fatal("sampling silently disabled")
	}
	if _, err := os.Stat(health); !os.IsNotExist(err) {
		t.Fatal("artifact created before requirements validated")
	}
}

func TestRouterConfigRejectsURLAliasBeforeArtifacts(t *testing.T) {
	path, c := routerConfigInput(t)
	c.Replicas.Endpoints[1].URL = c.Replicas.Endpoints[0].URL + "/"
	c.Observations.PairTraceFraction = 1
	raw, _ := json.Marshal(c)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	health := filepath.Join(t.TempDir(), "health.jsonl")
	trace := filepath.Join(t.TempDir(), "trace.jsonl")
	var out, logs bytes.Buffer
	args := append(routerConfigArgs(path, health), "--trace-file", trace)
	if err := run(context.Background(), args, &out, &logs); err == nil {
		t.Fatal("alias accepted")
	}
	for _, name := range []string{health, trace} {
		if _, err := os.Stat(name); !os.IsNotExist(err) {
			t.Fatalf("invalid membership created %s: %v", name, err)
		}
	}
	if out.Len() != 0 || strings.Contains(logs.String(), "ARR_SERVICE_CONFIG") {
		t.Fatal("invalid membership produced startup/raw evidence")
	}
}
