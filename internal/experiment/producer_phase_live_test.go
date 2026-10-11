package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

type observedSource struct {
	anchor  ProducerAnchor
	receipt time.Time
}

// Named buffers prevent io.Copy's ReaderFrom optimization bypassing Write.
type liveAnchorCapture struct {
	raw     bytes.Buffer
	pending []byte
	source  chan observedSource
	seen    bool
}

func (s *liveAnchorCapture) Write(p []byte) (int, error) {
	if s.raw.Len()+len(p) > 1<<20 {
		return 0, errors.New("native fixture log overflow")
	}
	_, _ = s.raw.Write(p)
	s.pending = append(s.pending, p...)
	for {
		end := bytes.IndexByte(s.pending, '\n')
		if end < 0 {
			if len(s.pending) > 64<<10 {
				return 0, errors.New("native fixture line overflow")
			}
			break
		}
		line := s.pending[:end]
		s.pending = s.pending[end+1:]
		if len(line) > 64<<10 {
			return 0, errors.New("native fixture line overflow")
		}
		if len(line) == 0 || line[0] != '{' {
			continue
		}
		var entry struct {
			Message string `json:"msg"`
			Level   string `json:"level"`
		}
		if json.Unmarshal(line, &entry) != nil || entry.Level == "error" {
			return 0, errors.New("native producer observation error")
		}
		if strings.HasPrefix(entry.Message, "ARR_ANCHOR ") {
			anchor, err := DecodeProducerAnchor([]byte(strings.TrimPrefix(entry.Message, "ARR_ANCHOR ")))
			if err != nil || s.seen {
				return 0, ErrProducerClock
			}
			s.seen = true
			s.source <- observedSource{anchor, time.Now()}
		}
	}
	return len(p), nil
}

func TestProducerPhaseLive(t *testing.T) {
	binary := os.Getenv("ARR_K6_BINARY")
	if binary == "" {
		t.Skip("ARR_K6_BINARY not set")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	version, err := exec.CommandContext(ctx, binary, "version").Output()
	if err != nil || !strings.HasPrefix(string(version), "k6 v2.3.0 ") {
		t.Fatal("pinned k6 required", err)
	}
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
	clock, err := NewProducerClock(runID, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	clockServer := httptest.NewServer(clock)
	defer clockServer.Close()
	args := []string{"run", "--quiet", "--no-usage-report", "--new-machine-readable-summary=false", "--log-format=json", "--log-output=stdout", "--env", "ARR_LOAD_PLAN=" + path, "--env", "ARR_CLOCK_ENDPOINT=" + clockServer.URL + "/clock/v1/probe", filepath.Join("..", "..", "load", "workload.mjs")}
	command := exec.CommandContext(ctx, binary, args...)
	command.WaitDelay = time.Second
	capture := &liveAnchorCapture{source: make(chan observedSource, 1)}
	var stderr bytes.Buffer
	command.Stdout, command.Stderr = capture, &stderr
	if err := command.Start(); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	joined := false
	defer func() {
		if !joined {
			_ = command.Process.Kill()
			<-done
		}
	}()
	var source observedSource
	select {
	case source = <-capture.source:
	case err := <-done:
		joined = true
		t.Fatal("producer exited before source", err, capture.raw.String(), stderr.String())
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	if completed.Load() == 0 {
		// Marker precedes the first request; no guessed launch-time fallback.
		if source.anchor.IterationIndex != 0 {
			t.Fatal("unexpected marker")
		}
	}
	binding, rows, err := controller.RunProducerEvents(ctx, clock, source.anchor, source.receipt, time.Second)
	if err != nil || !recorded || len(rows) != 1 || rows[0].Outcome != "applied" || rows[0].AnchorUncertaintyNS != nil || *rows[0].ActualLowerOffsetNS < 0 || completed.Load() < 10 {
		t.Fatal("phase not dispatched under live arrivals", err, rows, completed.Load())
	}
	select {
	case err := <-done:
		joined = true
		t.Fatal("fault dispatched after producer termination", err)
	default:
	}
	select {
	case err := <-done:
		joined = true
		if err != nil {
			t.Fatal("producer failed", err, stderr.String())
		}
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	if completed.Load() < 50 || binding.H1Eligible || binding.ClockErrorBoundNS != nil {
		t.Fatal("missing workload/false precision", completed.Load(), binding)
	}
	writeProducerFixture(t, "phase-live", source.anchor, binding)
	exportControlFixture(t, "producer-phase-live", append(initial, rows...))
}
