package experiment

import (
	"context"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// Actual SDK executable and actual native owner; synthetic HTTP/admin services.
// Opt-in fixtures never certify scientific eligibility or absolute clock error.
func TestMonotonicNativeProducerLive(t *testing.T) {
	binary := os.Getenv("ARR_MONOTONIC_K6_BINARY")
	if binary == "" {
		t.Skip("ARR_MONOTONIC_K6_BINARY not set")
	}
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"normal", "cancel", "wrong_script"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			if root := os.Getenv("ARR_MONOTONIC_NATIVE_FIXTURE_DIR"); root != "" {
				dir = filepath.Join(root, mode)
				if err := os.MkdirAll(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			write := func(name string, value any) error {
				raw, err := json.MarshalIndent(value, "", "  ")
				if err != nil {
					return err
				}
				return os.WriteFile(filepath.Join(dir, name), append(raw, '\n'), 0600)
			}
			var works atomic.Int64
			httpRows, err := os.Create(filepath.Join(dir, "http-observations.jsonl"))
			if err != nil {
				t.Fatal(err)
			}
			defer httpRows.Close()
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var request struct {
					RequestID string `json:"request_id"`
					RunID     string `json:"run_id"`
					WorkIndex int64  `json:"work_index"`
					WorkClass string `json:"work_class"`
				}
				if r.Method != "POST" || r.URL.Path != "/v1/work" || json.NewDecoder(r.Body).Decode(&request) != nil {
					http.Error(w, "bad work", 400)
					return
				}
				works.Add(1)
				row, _ := json.Marshal(request)
				if _, err := httpRows.Write(append(row, '\n')); err != nil {
					http.Error(w, "fixture observation failed", 500)
					return
				}
				w.Header().Set("Content-Type", "application/json")
				_ = json.NewEncoder(w).Encode(map[string]any{"schema_version": 1, "run_id": streamRun, "request_id": request.RequestID, "replica_id": "synthetic-replica", "result": "xx"})
			}))
			defer server.Close()
			plan := LoadPlan{SchemaVersion: 1, ProtocolVersion: 2, RunID: streamRun, Endpoint: server.URL + "/v1/work", WorkloadSeed: "1001", Profile: "delay", ResponseBytes: 2, StartRateRPS: 30, Stages: []LoadStage{{DurationMS: 3000, TargetRateRPS: 30}}, PreallocatedVUs: 4, MaxVUs: 4, ClientDeadlineMS: 2500, GracefulStopMS: 5000}
			if err := write("load-plan.json", plan); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(dir, "k6-config.json"), []byte("{}"), 0600); err != nil {
				t.Fatal(err)
			}
			stdout, err := os.Create(filepath.Join(dir, "k6.stdout"))
			if err != nil {
				t.Fatal(err)
			}
			defer stdout.Close()
			stderr, err := os.Create(filepath.Join(dir, "k6.stderr"))
			if err != nil {
				t.Fatal(err)
			}
			defer stderr.Close()
			clients, err := os.Create(filepath.Join(dir, "client-events.jsonl"))
			if err != nil {
				t.Fatal(err)
			}
			defer clients.Close()
			var clientCount int64
			var summary map[string]any
			record := func(r ProducerRecord) error {
				switch r.Kind {
				case "monotonic_anchor":
					return os.WriteFile(filepath.Join(dir, "source.json"), append(r.Payload, '\n'), 0600)
				case "monotonic_summary":
					if err := json.Unmarshal(r.Payload, &summary); err != nil {
						return err
					}
					return write("summary.json", summary)
				case "client":
					clientCount++
					_, err := clients.Write(append(r.Payload, '\n'))
					return err
				default:
					return ErrProducerOutput
				}
			}
			script := "monotonic-bound-workload.mjs"
			if mode == "wrong_script" {
				script = "workload.mjs"
			}
			ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
			defer cancel()
			// The owner must not inherit another source mode or private credentials.
			t.Setenv("ARR_MONOTONIC_DIRECT", "untrusted")
			t.Setenv("ARR_CLOCK_TOKEN", "untrusted")
			p, err := StartNativeProducer(ctx, ProducerOptions{RunID: streamRun, Binary: ref.Path, Script: filepath.Join("..", "..", "load", script), LoadPlanPath: filepath.Join(dir, "load-plan.json"), ConfigPath: filepath.Join(dir, "k6-config.json"), Stdout: stdout, Stderr: stderr, Record: record, MaxStdoutBytes: 2 << 20, MonotonicReference: &ref})
			if err != nil {
				t.Fatal(err)
			}
			defer p.Close()
			if _, err := p.AwaitAnchor(ctx); err == nil {
				t.Fatal("wrong await mode accepted")
			}
			source, sourceErr := p.AwaitMonotonicAnchor(ctx)
			if mode == "wrong_script" {
				if sourceErr == nil || p.Wait(ctx) == nil || works.Load() != 0 {
					t.Fatal("wrong script ran workload", sourceErr, works.Load())
				}
			} else {
				if sourceErr != nil {
					t.Fatal(sourceErr)
				}
				if mode == "cancel" {
					if p.Close() == nil {
						t.Fatal("canceled producer accepted")
					}
				} else {
					var adminCalls atomic.Int64
					controller := phaseController(t, ControlOptions{RecordMonotonicBinding: func(b MonotonicProducerBinding) error { return write("binding.json", b) }}, &adminCalls)
					cfg := controlConfig(t)
					cfg.Events = []ConfigEvent{{OffsetS: .05, EventID: "actual-source-event", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
					if _, err := controller.Initialize(ctx, cfg); err != nil {
						t.Fatal(err)
					}
					binding, rows, err := controller.RunMonotonicProducerEvents(ctx, p.Clock(), source.Source, source.Receipt, 500*time.Millisecond)
					if err != nil || len(rows) != 1 || rows[0].Outcome != "applied" || binding.H1Eligible || binding.H2Eligible {
						t.Fatal(rows, err)
					}
					if err := write("timeline.json", rows); err != nil {
						t.Fatal(err)
					}
					if err := p.Wait(ctx); err != nil {
						t.Fatal(err)
					}
					if clientCount < 89 || clientCount > 90 || works.Load() != clientCount || summary["actual"] != float64(clientCount) || summary["dropped_iterations"] != float64(0) {
						t.Fatal("HTTP/accounting mismatch", clientCount, works.Load(), summary)
					}
				}
			}
			if err := ref.Check(); err != nil {
				t.Fatal(err)
			}
			if !p.completedForTest() {
				t.Fatal("child not joined")
			}
			var endpoint string
			for _, entry := range p.command.Env {
				if strings.HasPrefix(entry, "ARR_CLOCK_ENDPOINT=") {
					endpoint = strings.TrimPrefix(entry, "ARR_CLOCK_ENDPOINT=")
				}
			}
			u, err := url.Parse(endpoint)
			if err != nil {
				t.Fatal(err)
			}
			if conn, err := net.DialTimeout("tcp", u.Host, 100*time.Millisecond); err == nil {
				conn.Close()
				t.Fatal("owned listener still open")
			}
			if err := write("reference.json", ref); err != nil {
				t.Fatal(err)
			}
			exitError := ""
			if p.result != nil {
				exitError = p.result.Error()
			}
			if err := write("report.json", map[string]any{"kind": "native_monotonic_producer_functional_fixture", "mode": mode, "http_calls": works.Load(), "client_records": clientCount, "child_joined": true, "listener_closed": true, "research_results": false, "source_verified": false, "accuracy_verified": false, "accepted": p.result == nil, "exit_error": exitError}); err != nil {
				t.Fatal(err)
			}
			if err := clients.Close(); err != nil {
				t.Fatal(err)
			}
			if err := stdout.Close(); err != nil {
				t.Fatal(err)
			}
			if err := stderr.Close(); err != nil {
				t.Fatal(err)
			}
			if err := httpRows.Close(); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func (p *NativeProducer) completedForTest() bool {
	select {
	case <-p.done:
		return true
	default:
		return false
	}
}

func TestMonotonicAwaitRejectsQueuedFailure(t *testing.T) {
	clock, source, _ := monoFixture(t)
	stream := newMonotonicProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return nil }, func() {})
	stream.monotonicAnchor <- MonotonicProducerObservation{source, time.Now()}
	p := &NativeProducer{clock: clock, stream: stream, done: make(chan struct{}), result: ErrProducerOutput}
	close(p.done)
	if _, err := p.AwaitMonotonicAnchor(context.Background()); err == nil {
		t.Fatal("failed child released queued source")
	}
	if len(stream.monotonicAnchor) != 1 {
		t.Fatal("failed child source consumed")
	}
}
