package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

func TestProducerPhaseLive(t *testing.T) {
	binary := os.Getenv("ARR_K6_BINARY")
	if binary == "" {
		t.Skip("ARR_K6_BINARY not set")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	const runID = "synthetic_test_fixture"
	cfg := controlConfig(t)
	cfg.ExperimentID = "synthetic_phase"
	cfg.Arrivals.ReferenceCapacityRPS = 100
	rate := 30
	cfg.Arrivals.StartRateRPS = &rate
	cfg.Arrivals.Stages = []ArrivalStage{{DurationS: 2, RateRPS: 30, Transition: "hold"}}
	cfg.Arrivals.PreallocatedVUs, cfg.Arrivals.MaxVUs = 4, 4
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "live-boundary", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 2, Available: true}}}
	targets := make([]AdminTarget, 4)
	var completed atomic.Int64
	for i := range targets {
		id := fmt.Sprintf("replica-%d", i+1)
		pool, err := replica.New(replica.Config{ID: id, RunID: runID, Workers: 4, QueueCapacity: 64, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: 10 * time.Millisecond, Short: 10 * time.Millisecond, Long: 10 * time.Millisecond, ResponseBytes: 256, Seed: cfg.Seeds.Workload}}, replica.Options{OnTerminal: func(replica.Event) { completed.Add(1) }})
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = pool.Close(context.Background()) })
		mux := http.NewServeMux()
		mux.Handle("/v1/work", replica.DataHandler(pool))
		mux.Handle("/", replica.AdminHandler(pool))
		server := httptest.NewServer(mux)
		t.Cleanup(server.Close)
		targets[i] = AdminTarget{ID: id, Origin: server.URL}
		cfg.Replicas.Endpoints[i].URL = server.URL
	}
	var recorded bool
	controller, err := NewController(runID, targets, ControlOptions{Timeout: time.Second, RecordBinding: func(ProducerBinding) error { recorded = true; return nil }})
	if err != nil {
		t.Fatal(err)
	}
	defer controller.Close()
	initial, err := controller.Initialize(ctx, cfg)
	if err != nil || len(initial) != 4 {
		t.Fatal("initial state prerequisite", err, initial)
	}
	resolution, err := ResolveLoad(cfg, ResolveOptions{RunID: runID, Endpoint: targets[0].Origin + "/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	directory := t.TempDir()
	path := filepath.Join(directory, "load-plan.json")
	plan, _ := json.Marshal(resolution.LoadPlan)
	if err := os.WriteFile(path, plan, 0600); err != nil {
		t.Fatal(err)
	}
	configPath := filepath.Join(directory, "k6-config.json")
	if err := os.WriteFile(configPath, []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	var stdout, stderr, clientRaw, summaryRaw bytes.Buffer
	var clients atomic.Int64
	producer, err := StartNativeProducer(ctx, ProducerOptions{RunID: runID, Binary: binary, Script: filepath.Join("..", "..", "load", "workload.mjs"), LoadPlanPath: path, ConfigPath: configPath, Stdout: &stdout, Stderr: &stderr, MaxStdoutBytes: 1 << 20, Record: func(r ProducerRecord) error {
		if r.Kind == "client" {
			clients.Add(1)
			clientRaw.Write(r.Payload)
			clientRaw.WriteByte('\n')
		}
		if r.Kind == "summary" {
			summaryRaw.Write(r.Payload)
		}
		return nil
	}})
	if err != nil {
		t.Fatal(err)
	}
	defer producer.Close()
	source, err := producer.AwaitAnchor(ctx)
	if err != nil {
		t.Fatal("producer source", err)
	}
	if completed.Load() == 0 {
		// Marker precedes the first request; no guessed launch-time fallback.
		if source.Source.IterationIndex != 0 {
			t.Fatal("unexpected marker")
		}
	}
	binding, rows, err := controller.RunProducerEvents(ctx, producer.Clock(), source.Source, source.Receipt, time.Second)
	if err != nil || !recorded || len(rows) != 1 || rows[0].Outcome != "applied" || rows[0].AnchorUncertaintyNS != nil || *rows[0].ActualLowerOffsetNS < 0 || completed.Load() < 10 {
		t.Fatal("phase not dispatched under live arrivals", err, rows, completed.Load())
	}
	select {
	case <-producer.done:
		t.Fatal("fault dispatched after producer termination", producer.Wait(ctx))
	default:
	}
	if err := producer.Wait(ctx); err != nil {
		_ = producer.Close()
		t.Fatal("producer failed", err, stderr.String())
	}
	if completed.Load() < 50 || clients.Load() != completed.Load() || binding.H1Eligible || binding.ClockErrorBoundNS != nil {
		t.Fatal("missing workload/false precision", completed.Load(), binding)
	}
	writeProducerFixture(t, "phase-live", source.Source, binding)
	exportControlFixture(t, "producer-phase-live", append(initial, rows...))
	if dir := os.Getenv("ARR_CLOCK_FIXTURE_DIR"); dir != "" {
		for name, raw := range map[string][]byte{"phase-live-k6.stdout": stdout.Bytes(), "phase-live-k6.stderr": stderr.Bytes(), "phase-live-client.jsonl": clientRaw.Bytes(), "phase-live-generator.summary": summaryRaw.Bytes()} {
			if err := os.WriteFile(filepath.Join(dir, name), raw, 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
}
