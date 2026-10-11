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
	"path/filepath"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

func nativeRunFixture(t *testing.T, warmup int, initialFail bool) (LoadResolution, []AdminTarget, *atomic.Int64) {
	t.Helper()
	cfg := controlConfig(t)
	cfg.Arrivals.ReferenceCapacityRPS = 100
	rate := 30
	cfg.Arrivals.StartRateRPS = &rate
	cfg.Arrivals.Stages = []ArrivalStage{{DurationS: 2, RateRPS: 30, Transition: "hold"}}
	cfg.Arrivals.PreallocatedVUs, cfg.Arrivals.MaxVUs = 4, 4
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "measure-zero", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 2, Available: true}}}
	var applied atomic.Int64
	targets := make([]AdminTarget, 4)
	for i := range targets {
		id := fmt.Sprintf("replica-%d", i+1)
		pool, err := replica.New(replica.Config{ID: id, RunID: streamRun, Workers: 4, QueueCapacity: 64, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: 10 * time.Millisecond, Short: 10 * time.Millisecond, Long: 10 * time.Millisecond, ResponseBytes: 256, Seed: cfg.Seeds.Workload}}, replica.Options{})
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = pool.Close(context.Background()) })
		admin := replica.AdminHandler(pool)
		mux := http.NewServeMux()
		mux.Handle("/v1/work", replica.DataHandler(pool))
		mux.Handle("/", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method == "PUT" {
				applied.Add(1)
				if initialFail {
					http.Error(w, "failed", 500)
					return
				}
			}
			admin.ServeHTTP(w, r)
		}))
		server := httptest.NewServer(mux)
		t.Cleanup(server.Close)
		targets[i] = AdminTarget{ID: id, Origin: server.URL}
		cfg.Replicas.Endpoints[i].URL = server.URL
	}
	r, err := ResolveLoad(cfg, ResolveOptions{RunID: streamRun, Endpoint: targets[0].Origin + "/v1/work", WarmupSeconds: warmup, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	return r, targets, &applied
}
func runOptions(t *testing.T, targets []AdminTarget) NativeRunOptions {
	t.Helper()
	script := filepath.Join(t.TempDir(), "workload.mjs")
	if err := os.WriteFile(script, []byte("runner_hold"), 0600); err != nil {
		t.Fatal(err)
	}
	return NativeRunOptions{Directory: filepath.Join(t.TempDir(), "run"), Targets: targets, Binary: os.Args[0], Script: script, ArtifactBudgetBytes: 1 << 20, AdminTimeout: time.Second}
}
func TestNativeRunValidatesBeforeArtifactsOrCommands(t *testing.T) {
	r, targets, calls := nativeRunFixture(t, 1, false)
	opts := runOptions(t, targets)
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	for _, mode := range []string{"mismatch", "targets", "process", "directory"} {
		t.Run(mode, func(t *testing.T) {
			cfgCopy := r
			cfgCopy.Config.Events = append([]ConfigEvent(nil), r.Config.Events...)
			optsCopy := opts
			switch mode {
			case "mismatch":
				cfgCopy.MeasurementEndOffsetMS++
			case "targets":
				optsCopy.Targets = []AdminTarget{targets[0]}
			case "process":
				cfgCopy.Config.Events[0] = ConfigEvent{OffsetS: 0, EventID: "stop", Type: "stop", ReplicaIDs: []string{"replica-1"}}
			case "directory":
				optsCopy.Directory = t.TempDir()
			}
			_, err := RunNative(ctx, cfgCopy, optsCopy)
			if err == nil || calls.Load() != 0 {
				t.Fatal("invalid execution caused commands", err, calls.Load())
			}
		})
	}
}
func TestNativeRunFailedInitialACKPreventsProducerLaunch(t *testing.T) {
	r, targets, calls := nativeRunFixture(t, 1, true)
	opts := runOptions(t, targets)
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	receipt, err := RunNative(ctx, r, opts)
	if err == nil || receipt.Status != "invalid" || receipt.ClientEvents != 0 || calls.Load() != 4 {
		t.Fatal(receipt, err, calls.Load())
	}
	raw, readErr := os.ReadFile(filepath.Join(opts.Directory, "k6.stdout"))
	if readErr != nil || len(raw) != 0 {
		t.Fatal("producer launched before initial ACK", readErr, string(raw))
	}
	if _, err := os.Stat(filepath.Join(opts.Directory, "execution-receipt.json")); err != nil {
		t.Fatal("partial receipt missing", err)
	}
}
func TestNativeRunCancellationJoinsAndRetainsPlannedRows(t *testing.T) {
	r, targets, _ := nativeRunFixture(t, 3, false)
	opts := runOptions(t, targets)
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	done := make(chan error, 1)
	var receipt ExecutionReceipt
	go func() { var err error; receipt, err = RunNative(ctx, r, opts); done <- err }()
	deadline := time.Now().Add(5 * time.Second)
	for {
		if _, err := os.Stat(filepath.Join(opts.Directory, "producer-binding.json")); err == nil {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("no live binding before cancellation")
		}
		time.Sleep(5 * time.Millisecond)
	}
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) || receipt.Status != "aborted" {
			t.Fatal(receipt, err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("owned processes not joined")
	}
	raw, err := os.ReadFile(filepath.Join(opts.Directory, "timeline.jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	var row TimelineEvent
	lines := bytes.Split(bytes.TrimSpace(raw), []byte{'\n'})
	if len(lines) != 5 || json.Unmarshal(lines[4], &row) != nil || row.Attempted || row.SentUTC != nil || row.ActualLowerOffsetNS != nil {
		t.Fatal("planned fault lost/fabricated", string(raw))
	}
	if receipt.PhysicalComplete || receipt.H1Eligible || receipt.H2Eligible || receipt.ResearchResults {
		t.Fatal("false scientific receipt", receipt)
	}
}

func TestNativeCompletionUsesConditionalIntervalNotMidpoint(t *testing.T) {
	origin := time.Now()
	for _, tc := range []struct {
		elapsed time.Duration
		want    string
	}{{7 * time.Millisecond, "before_conditional_lower"}, {9 * time.Millisecond, "inside_conditional_interval"}, {13 * time.Millisecond, "after_conditional_upper"}} {
		if got := nativeCompletionRelation(origin, 4*time.Millisecond, 10*time.Millisecond, origin.Add(tc.elapsed)); got != tc.want {
			t.Fatal(tc, got)
		}
	}
}

func TestLoadResolutionRejectsOmittedAndContradictoryFields(t *testing.T) {
	r, _, _ := nativeRunFixture(t, 1, false)
	raw, _ := json.Marshal(r)
	path := filepath.Join(t.TempDir(), "resolution.json")
	write := func(data []byte) {
		t.Helper()
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write(raw)
	if _, err := LoadResolutionFile(path); err != nil {
		t.Fatal("valid resolution rejected", err)
	}
	for _, key := range r.RequiredKeys() {
		for _, null := range []bool{false, true} {
			var fields map[string]json.RawMessage
			_ = json.Unmarshal(raw, &fields)
			if null {
				fields[key] = json.RawMessage("null")
			} else {
				delete(fields, key)
			}
			data, _ := json.Marshal(fields)
			write(data)
			if _, err := LoadResolutionFile(path); err == nil {
				t.Fatal("missing/null resolution field accepted", key, null)
			}
		}
	}
	r.MeasurementEndOffsetMS++
	raw, _ = json.Marshal(r)
	write(raw)
	if _, err := LoadResolutionFile(path); err == nil {
		t.Fatal("load/config phase mismatch accepted")
	}
}
