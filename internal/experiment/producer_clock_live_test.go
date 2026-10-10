package experiment

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// Opt-in, pinned native producer protocol fixture; no Docker/scientific runs.
func TestProducerClockLive(t *testing.T) {
	binary := os.Getenv("ARR_K6_BINARY")
	if binary == "" {
		t.Skip("ARR_K6_BINARY not set")
	}
	versionCtx, versionCancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer versionCancel()
	version, versionErr := exec.CommandContext(versionCtx, binary, "version").Output()
	if versionErr != nil || !strings.HasPrefix(string(version), "k6 v2.3.0 ") {
		t.Fatal("pinned k6 v2.3.0 required", versionErr, string(version))
	}
	for _, mode := range []string{"bound", "passive", "failed_probe"} {
		t.Run(mode, func(t *testing.T) {
			launch := time.Now()
			clock, err := NewProducerClock("synthetic_test_fixture", launch)
			if err != nil {
				t.Fatal(err)
			}
			var workCount atomic.Int64
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path == "/clock/v1/probe" {
					if mode == "failed_probe" {
						http.Error(w, "synthetic probe failure", 409)
						return
					}
					clock.ServeHTTP(w, r)
					return
				}
				if r.URL.Path != "/v1/work" || r.Method != "POST" {
					http.Error(w, "bad work", 404)
					return
				}
				var request struct {
					RequestID string `json:"request_id"`
				}
				if json.NewDecoder(r.Body).Decode(&request) != nil {
					http.Error(w, "bad work", 400)
					return
				}
				workCount.Add(1)
				w.Header().Set("Content-Type", "application/json")
				_ = json.NewEncoder(w).Encode(map[string]any{"schema_version": 1, "run_id": "synthetic_test_fixture", "request_id": request.RequestID, "replica_id": "synthetic-replica", "result": "xx"})
			}))
			defer server.Close()
			dir := t.TempDir()
			planPath := filepath.Join(dir, "load-plan.json")
			plan := LoadPlan{SchemaVersion: 1, ProtocolVersion: 2, RunID: "synthetic_test_fixture", Endpoint: server.URL + "/v1/work", WorkloadSeed: "1001", Profile: "delay", ResponseBytes: 2, IndexOffset: 0, StartRateRPS: 30, Stages: []LoadStage{{DurationMS: 1000, TargetRateRPS: 30}}, PreallocatedVUs: 4, MaxVUs: 4, ClientDeadlineMS: 2500, GracefulStopMS: 5000}
			raw, _ := json.Marshal(plan)
			if err := os.WriteFile(planPath, raw, 0600); err != nil {
				t.Fatal(err)
			}
			ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
			defer cancel()
			args := []string{"run", "--quiet", "--no-usage-report", "--new-machine-readable-summary=false", "--log-format=json", "--log-output=stdout", "--env", "ARR_LOAD_PLAN=" + planPath}
			if mode != "passive" {
				args = append(args, "--env", "ARR_CLOCK_ENDPOINT="+server.URL+"/clock/v1/probe")
			}
			args = append(args, filepath.Join("..", "..", "load", "workload.mjs"))
			cmd := exec.CommandContext(ctx, binary, args...)
			// k6 is pinned; this 1s fixture produces at most a bounded small log.
			var stdout, stderr bytes.Buffer
			cmd.Stdout = &stdout
			cmd.Stderr = &stderr
			runErr := cmd.Run()
			receipt := time.Now()
			if ctx.Err() != nil {
				t.Fatal("producer timeout", ctx.Err())
			}
			if mode == "failed_probe" {
				if runErr == nil || workCount.Load() != 0 || bytes.Contains(stdout.Bytes(), []byte("ARR_ANCHOR")) || bytes.Contains(stdout.Bytes(), []byte("ARR_EVENT")) {
					t.Fatal("failed probe allowed workload", runErr, workCount.Load(), stdout.String())
				}
				return
			}
			if runErr != nil {
				t.Fatal(runErr, stdout.String(), stderr.String())
			}
			var anchor ProducerAnchor
			anchorCount, eventCount, summaryCount := 0, 0, 0
			var actual, terminal int64
			scanner := bufio.NewScanner(bytes.NewReader(stdout.Bytes()))
			for scanner.Scan() {
				line := scanner.Text()
				if strings.HasPrefix(line, "ARR_SUMMARY ") {
					summaryCount++
					var s struct {
						Actual   int64 `json:"actual"`
						Terminal int64 `json:"terminal"`
					}
					if json.Unmarshal([]byte(strings.TrimPrefix(line, "ARR_SUMMARY ")), &s) != nil {
						t.Fatal("bad summary")
					}
					actual, terminal = s.Actual, s.Terminal
					continue
				}
				if !strings.HasPrefix(line, "{") {
					continue
				}
				var log struct{ Level, Msg, Source string }
				if json.Unmarshal([]byte(line), &log) != nil {
					t.Fatal("bad log")
				}
				if log.Level == "error" {
					t.Fatal(log.Msg)
				}
				if strings.HasPrefix(log.Msg, "ARR_ANCHOR ") {
					anchorCount++
					if log.Source != "console" {
						t.Fatal("wrong source")
					}
					anchor, err = DecodeProducerAnchor([]byte(strings.TrimPrefix(log.Msg, "ARR_ANCHOR ")))
					if err != nil {
						t.Fatal(err)
					}
				}
				if strings.HasPrefix(log.Msg, "ARR_EVENT ") {
					if anchorCount != 1 {
						t.Fatal("attempt before origin marker")
					}
					eventCount++
					var e struct{ Outcome string }
					if json.Unmarshal([]byte(strings.TrimPrefix(log.Msg, "ARR_EVENT ")), &e) != nil || e.Outcome != "success" {
						t.Fatal("bad terminal", log.Msg)
					}
				}
			}
			if scanner.Err() != nil || anchorCount != 1 || summaryCount != 1 || eventCount < 20 || int64(eventCount) != workCount.Load() || actual != workCount.Load() || terminal != actual {
				t.Fatal("counter/marker mismatch", scanner.Err(), anchorCount, eventCount, summaryCount, workCount.Load(), actual, terminal)
			}
			binding, err := clock.Bind(anchor, receipt, 0)
			if mode == "passive" {
				if err == nil || len(anchor.ClockProbes) != 0 {
					t.Fatal("passive source certified")
				}
				return
			}
			if err != nil {
				t.Fatal(err, anchor)
			}
			if len(binding.HostProbes) != 3 || binding.Anchor.Uncertainty != nil || binding.H1Eligible || binding.H2Eligible {
				t.Fatal("accuracy inferred", binding)
			}
			writeProducerFixture(t, "live", anchor, binding)
			t.Logf("native producer: probes=3 anchors=1 work=%d, conditional width=%dns, accuracy unknown", workCount.Load(), binding.ConditionalIntervalWidthNS)
		})
	}
}

func writeProducerFixture(t *testing.T, prefix string, a ProducerAnchor, b ProducerBinding) {
	t.Helper()
	dir := os.Getenv("ARR_CLOCK_FIXTURE_DIR")
	if dir == "" {
		return
	}
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	for name, value := range map[string]any{"producer-anchor": a, "producer-binding": b} {
		raw, err := json.MarshalIndent(value, "", "  ")
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, prefix+"-"+name+".json"), raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
}
