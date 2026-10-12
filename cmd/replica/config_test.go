package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func replicaConfigInput(t *testing.T) string {
	t.Helper()
	c, err := experiment.LoadConfig("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	c.Replicas.Workers, c.Replicas.QueueCapacity = 3, 0
	c.Seeds.Workload, c.Seeds.Fault = ^uint64(0), 876543
	c.Workload.MeanServiceMS, c.Workload.ShortMS, c.Workload.LongMS = 13, 13, 13
	c.Workload.ResponseBytes = 77
	c.Resources.Replica.GOMAXPROCS = 2
	raw, _ := json.Marshal(c)
	path := filepath.Join(t.TempDir(), "config.json")
	if err = os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestReplicaConfigAppliesAndRestoresRuntime(t *testing.T) {
	path := replicaConfigInput(t)
	previous := runtime.GOMAXPROCS(0)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	var out, logs bytes.Buffer
	if err := run(ctx, []string{"--config", path, "--run-id", "config_run", "--id", "replica-3", "--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0"}, &out, &logs); err != nil {
		t.Fatal(err)
	}
	line := strings.Split(logs.String(), "\n")[0]
	var diag struct {
		GOMAXPROCS int                       `json:"gomaxprocs"`
		Startup    experiment.ReplicaStartup `json:"startup"`
	}
	if !strings.HasPrefix(line, "ARR_SERVICE_CONFIG ") || json.Unmarshal([]byte(strings.TrimPrefix(line, "ARR_SERVICE_CONFIG ")), &diag) != nil || diag.GOMAXPROCS != 2 || diag.Startup.Pool.ID != "replica-3" || diag.Startup.Pool.Workers != 3 || diag.Startup.Pool.QueueCapacity != 0 || diag.Startup.Pool.Workload.Seed != ^uint64(0) || diag.Startup.Pool.FaultSeed != 876543 || diag.Startup.Pool.Workload.Mean.Milliseconds() != 13 || runtime.GOMAXPROCS(0) != previous || !strings.Contains(out.String(), `"phase":"shutdown"`) {
		t.Fatal(logs.String(), out.String())
	}
}

func TestReplicaConfigRejectsIdentityAndOverridesBeforeBoot(t *testing.T) {
	path := replicaConfigInput(t)
	for _, extra := range [][]string{{"--workers", "4"}, {"--queue", "0"}, {"--workload-seed", "1"}, {"--mean", "10ms"}, {"--profile", "delay"}, {"--raw-buffer", "65536"}, {"--version"}, {"--id", "foreign"}} {
		var out, logs bytes.Buffer
		a := append([]string{"--config", path, "--run-id", "config_run", "--id", "replica-3"}, extra...)
		if err := run(context.Background(), a, &out, &logs); err == nil || out.Len() != 0 {
			t.Fatal("invalid config served", extra, err, out.String())
		}
	}
	for _, a := range [][]string{{"--config", path}, {"--config", path, "--run-id", "x"}, {"--config", path, "--id", "replica-1"}, {"--config", ""}} {
		if err := run(context.Background(), a, io.Discard, io.Discard); err == nil {
			t.Fatal("missing identity accepted")
		}
	}
}

func TestReplicaConfigDiagnosticFailurePreventsBoot(t *testing.T) {
	path := replicaConfigInput(t)
	var out bytes.Buffer
	err := run(context.Background(), []string{"--config", path, "--run-id", "x", "--id", "replica-1"}, &out, failStartup{})
	if err == nil || out.Len() != 0 {
		t.Fatal("boot after failed diagnostic", err, out.String())
	}
}
