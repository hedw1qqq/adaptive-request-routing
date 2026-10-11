package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const streamRun = "synthetic_test_fixture"

// Only the test executable implements this tiny CLI fixture. A passing version
// preflight ensures configuration negatives cannot pass just because the
// executable rejects the version command before reaching the launch boundary.
func init() {
	if len(os.Args) < 2 {
		return
	}
	if os.Args[1] == "version" {
		fmt.Print("k6 v2.3.0 test-child\n")
		os.Exit(0)
	}
	if os.Args[1] == "run" {
		if script, err := os.ReadFile(os.Args[len(os.Args)-1]); err == nil && string(script) == "runner_hold" {
			var plan LoadPlan
			raw, err := os.ReadFile(os.Getenv("ARR_LOAD_PLAN"))
			if err != nil || json.Unmarshal(raw, &plan) != nil {
				os.Exit(19)
			}
			probes := make([]ProducerProbe, 0, 3)
			for i := 0; i < 3; i++ {
				sent := time.Now().UnixMilli()
				probe := fmt.Sprintf("p%d", i)
				body, _ := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "run_id": plan.RunID, "probe_id": probe, "sent_unix_ms": sent})
				response, err := http.Post(os.Getenv("ARR_CLOCK_ENDPOINT"), "application/json", bytes.NewReader(body))
				if err != nil {
					os.Exit(20)
				}
				_, _ = io.Copy(io.Discard, response.Body)
				response.Body.Close()
				if response.StatusCode != 200 {
					os.Exit(21)
				}
				probes = append(probes, ProducerProbe{probe, sent, time.Now().UnixMilli()})
			}
			now := time.Now().UnixMilli()
			anchor := ProducerAnchor{SchemaVersion: 1, ProtocolVersion: 2, Kind: "producer_anchor", RunID: plan.RunID, Scenario: "work", ScenarioStartUnixMS: now, ObservedUnixMS: now, ClockProbes: probes}
			b, _ := json.Marshal(anchor)
			fmt.Print(streamLog("ARR_ANCHOR " + string(b)))
			time.Sleep(time.Minute)
			os.Exit(0)
		}
		fmt.Print(streamLog(streamAnchor()))
		fmt.Print(streamSummary(0) + "\n")
		os.Exit(0)
	}
}

func streamAnchor() string {
	return `ARR_ANCHOR {"schema_version":1,"protocol_version":2,"kind":"producer_anchor","run_id":"synthetic_test_fixture","scenario":"work","iteration_index":0,"scenario_start_unix_ms":1000,"observed_unix_ms":1000,"clock_probes":[]}`
}
func streamSummary(n int) string {
	return fmt.Sprintf(`ARR_SUMMARY {"schema_version":1,"protocol_version":2,"run_id":"synthetic_test_fixture","planned":1,"actual":%d,"terminal":%d,"iterations":%d,"dropped_iterations":0,"preallocated_vus":1,"max_vus":1,"achieved_rate_rps":1,"k6_version":"2.3.0"}`, n, n, n)
}
func streamLog(message string) string {
	b, _ := json.Marshal(map[string]string{"level": "info", "msg": message})
	return string(b) + "\n"
}

// Catches chunk-boundary corruption, publication before persistence and source
// clock loss. Payload mutation must not affect the published anchor.
func TestProducerStreamPersistsBeforePublishingAndFlushesEOF(t *testing.T) {
	var raw bytes.Buffer
	var recorded []string
	s := newProducerStream(streamRun, 1<<20, &raw, func(r ProducerRecord) error {
		if raw.Len() == 0 || !monotonic(r.Receipt) {
			t.Fatal("record before raw persistence or no receipt")
		}
		recorded = append(recorded, r.Kind)
		for i := range r.Payload {
			r.Payload[i] = 'x'
		}
		return nil
	}, func() {})
	input := streamLog(streamAnchor()) + streamSummary(0)
	for i := range input {
		if _, err := s.Write([]byte{input[i]}); err != nil {
			t.Fatal(err)
		}
	}
	if err := s.finish(); err != nil {
		t.Fatal(err)
	}
	if raw.String() != input || strings.Join(recorded, ",") != "anchor,summary" {
		t.Fatal(raw.String(), recorded)
	}
	source := <-s.anchor
	if source.Source.RunID != streamRun || !monotonic(source.Receipt) {
		t.Fatal(source)
	}
}

func TestProducerStreamRejectsCorruptionOrderingAndCounts(t *testing.T) {
	for name, input := range map[string]string{
		"duplicate anchor":       streamLog(streamAnchor()) + streamLog(streamAnchor()),
		"foreign run":            streamLog(strings.ReplaceAll(streamAnchor(), streamRun, "foreign")),
		"duplicate envelope key": `{"level":"info","msg":"noise","msg":"shadow"}` + "\n",
		"error log":              `{"level":"error","msg":"failed"}` + "\n",
		"unknown marker":         streamLog("ARR_UNKNOWN {}"),
		"bad client":             streamLog(streamAnchor()) + streamLog("ARR_EVENT {}"),
		"summary before anchor":  streamSummary(0) + "\n",
		"summary count mismatch": streamLog(streamAnchor()) + streamSummary(1) + "\n",
		"duplicate summary":      streamLog(streamAnchor()) + streamSummary(0) + "\n" + streamSummary(0) + "\n",
		"missing summary":        streamLog(streamAnchor()),
		"invalid utf8":           string([]byte{0xff, '\n'}),
		"line overflow":          strings.Repeat("x", (64<<10)+1),
	} {
		t.Run(name, func(t *testing.T) {
			var canceled bool
			s := newProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return nil }, func() { canceled = true })
			_, err := s.Write([]byte(input))
			if err == nil {
				err = s.finish()
			}
			if !errors.Is(err, ErrProducerOutput) || !canceled {
				t.Fatal("corruption accepted", err, canceled)
			}
		})
	}
}

type producerFailedWriter struct{ err error }

func (w producerFailedWriter) Write([]byte) (int, error) { return 0, w.err }
func TestProducerStreamStorageAndRecorderErrors(t *testing.T) {
	want := errors.New("synthetic disk failure")
	for _, recorder := range []bool{false, true} {
		var writer io.Writer = producerFailedWriter{want}
		record := func(ProducerRecord) error { return nil }
		if recorder {
			writer = io.Discard
			record = func(ProducerRecord) error { return want }
		}
		s := newProducerStream(streamRun, 1<<20, writer, record, func() {})
		_, err := s.Write([]byte(streamLog(streamAnchor())))
		if !errors.Is(err, want) {
			t.Fatal(err)
		}
		select {
		case <-s.anchor:
			t.Fatal("unpersisted anchor published")
		default:
		}
	}
	var raw bytes.Buffer
	s := newProducerStream(streamRun, 3, &raw, func(ProducerRecord) error { return nil }, func() {})
	if _, err := s.Write([]byte("abcd")); !errors.Is(err, ErrProducerOutput) || raw.Len() > 3 {
		t.Fatal(err, raw.Len())
	}
}

type delayedProducerWriter struct{ completed time.Time }

func (w *delayedProducerWriter) Write(p []byte) (int, error) {
	time.Sleep(5 * time.Millisecond)
	w.completed = time.Now()
	return len(p), nil
}
func TestProducerReceiptPrecedesArtifactIOAndClientOrdering(t *testing.T) {
	w := &delayedProducerWriter{}
	s := newProducerStream(streamRun, 1<<20, w, func(ProducerRecord) error { return nil }, func() {})
	if _, err := s.Write([]byte(streamLog(streamAnchor()))); err != nil {
		t.Fatal(err)
	}
	a := <-s.anchor
	if !a.Receipt.Before(w.completed) {
		t.Fatal("disk delay substituted for receipt", a.Receipt, w.completed)
	}
	client, err := os.ReadFile(filepath.Join("..", "..", "tests", "fixtures", "contracts", "client-valid.json"))
	if err != nil {
		t.Fatal(err)
	}
	var persisted []string
	input := streamLog(streamAnchor()) + streamLog("ARR_EVENT "+string(client)) + streamSummary(1) + "\n"
	s = newProducerStream(streamRun, 1<<20, io.Discard, func(r ProducerRecord) error { persisted = append(persisted, r.Kind); return nil }, func() {})
	if _, err := s.Write([]byte(input)); err != nil {
		t.Fatal(err)
	}
	if err := s.finish(); err != nil || strings.Join(persisted, ",") != "anchor,client,summary" {
		t.Fatal(err, persisted)
	}
	for _, bad := range []string{streamLog("ARR_EVENT " + string(client)), input + streamLog("ARR_EVENT "+string(client))} {
		s = newProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return nil }, func() {})
		if _, err := s.Write([]byte(bad)); !errors.Is(err, ErrProducerOutput) {
			t.Fatal("client ordering accepted", err)
		}
	}
}

func TestProducerProcessChild(t *testing.T) {
	mode := os.Getenv("ARR_TEST_PRODUCER_MODE")
	if mode == "" {
		return
	}
	if mode == "env" && (os.Getenv("K6_VUS") != "" || os.Getenv("ARR_LOAD_PLAN") != "" || os.Getenv("HTTP_PROXY") != "") {
		os.Exit(18)
	}
	if mode == "stderr" {
		_, _ = os.Stderr.WriteString(strings.Repeat("x", (16<<10)+1))
		time.Sleep(time.Minute)
		os.Exit(0)
	}
	fmt.Print(streamLog(streamAnchor()))
	switch mode {
	case "wait":
		time.Sleep(time.Minute)
	case "nonzero":
		os.Exit(17)
	case "missing":
		os.Exit(0)
	case "overflow":
		fmt.Print(strings.Repeat("x", (64<<10)+1))
		time.Sleep(time.Minute)
	default:
		fmt.Print(streamSummary(0) + "\n")
	}
	os.Exit(0)
}

func ownedTestProducer(t *testing.T, ctx context.Context, mode string, record func(ProducerRecord) error) *NativeProducer {
	t.Helper()
	p, err := startProducer(ctx, ProducerOptions{RunID: streamRun, Stdout: io.Discard, Stderr: io.Discard, MaxStdoutBytes: 1 << 20, Record: record}, os.Args[0], []string{"-test.run=^TestProducerProcessChild$"}, append(producerEnvironment(), "ARR_TEST_PRODUCER_MODE="+mode))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = p.Close() })
	return p
}

func TestProducerLifecycleLiveAnchorObservationAndCancellation(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	var seen atomic.Int64
	p := ownedTestProducer(t, ctx, "wait", func(r ProducerRecord) error { seen.Add(1); return nil })
	a, err := p.AwaitAnchor(ctx)
	if err != nil || a.Source.RunID != streamRun || seen.Load() != 1 || !monotonic(a.Receipt) {
		t.Fatal(a, err, seen.Load())
	}
	observation, stop := context.WithCancel(ctx)
	stop()
	if err := p.Wait(observation); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	// Observation cancellation leaves the specific child alive; Close owns kill/join.
	select {
	case <-p.done:
		t.Fatal("observation killed producer")
	default:
	}
	if err := p.Close(); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	if err := p.Close(); !errors.Is(err, context.Canceled) {
		t.Fatal("Close not idempotent", err)
	}
	if p.command.ProcessState == nil {
		t.Fatal("child not joined")
	}
	for _, env := range p.command.Env {
		if strings.HasPrefix(env, "ARR_CLOCK_ENDPOINT=") {
			client := &http.Client{Timeout: time.Second}
			response, err := client.Get(strings.TrimPrefix(env, "ARR_CLOCK_ENDPOINT="))
			if response != nil {
				response.Body.Close()
			}
			if err == nil {
				t.Fatal("private listener survived Close")
			}
		}
	}
}

func TestProducerLifecycleCompletionFailuresAndParentCancel(t *testing.T) {
	for _, mode := range []string{"ok", "missing", "nonzero", "overflow", "stderr", "record"} {
		t.Run(mode, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
			defer cancel()
			record := func(ProducerRecord) error { return nil }
			want := errors.New("record failure")
			if mode == "record" {
				record = func(ProducerRecord) error { return want }
			}
			p := ownedTestProducer(t, ctx, mode, record)
			err := p.Wait(ctx)
			if mode == "ok" {
				if err != nil {
					t.Fatal(err)
				}
			} else if err == nil {
				t.Fatal("failed child declared successful")
			}
			if mode == "record" && !errors.Is(err, want) {
				t.Fatal(err)
			}
			if p.command.ProcessState == nil {
				t.Fatal("child not joined")
			}
		})
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	p := ownedTestProducer(t, ctx, "wait", func(ProducerRecord) error { return nil })
	if _, err := p.AwaitAnchor(ctx); err != nil {
		t.Fatal(err)
	}
	cancel()
	joinCtx, joinCancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer joinCancel()
	if err := p.Wait(joinCtx); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
}

// Prevent launch without artifact ownership/deadline or from an invalid plan.
func TestNativeProducerRejectsUnownedConfiguration(t *testing.T) {
	for _, opts := range []ProducerOptions{{}, {RunID: streamRun, Stdout: io.Discard, Stderr: io.Discard, MaxStdoutBytes: 1 << 20, Record: func(ProducerRecord) error { return nil }}} {
		if p, err := StartNativeProducer(context.Background(), opts); err == nil {
			_ = p.Close()
			t.Fatal("unsafe launch accepted")
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	cfg := controlConfig(t)
	r, err := ResolveLoad(cfg, ResolveOptions{RunID: streamRun, Endpoint: "http://127.0.0.1:1/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	planPath := filepath.Join(dir, "plan.json")
	raw, _ := json.Marshal(r.LoadPlan)
	if err := os.WriteFile(planPath, raw, 0600); err != nil {
		t.Fatal(err)
	}
	script := filepath.Join(dir, "workload.mjs")
	if err := os.WriteFile(script, []byte("export default function() {}"), 0600); err != nil {
		t.Fatal(err)
	}
	config := filepath.Join(dir, "config.json")
	for _, configRaw := range []string{`{"vus":50}`, `{"x":1,"x":2}`, `null`, `[]`} {
		if err := os.WriteFile(config, []byte(configRaw), 0600); err != nil {
			t.Fatal(err)
		}
		if p, err := StartNativeProducer(ctx, ProducerOptions{RunID: streamRun, Binary: os.Args[0], Script: script, LoadPlanPath: planPath, ConfigPath: config, Stdout: io.Discard, Stderr: io.Discard, Record: func(ProducerRecord) error { return nil }, MaxStdoutBytes: 1 << 20}); err == nil {
			_ = p.Close()
			t.Fatal("nonempty config accepted")
		}
	}
	if err := os.WriteFile(config, []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	opts := ProducerOptions{RunID: streamRun, Binary: os.Args[0], Script: script, LoadPlanPath: planPath, ConfigPath: config, Stdout: io.Discard, Stderr: io.Discard, Record: func(ProducerRecord) error { return nil }, MaxStdoutBytes: 1 << 20}
	p, err := StartNativeProducer(ctx, opts)
	if err != nil {
		t.Fatal("valid configuration rejected", err)
	}
	defer p.Close()
	if err := p.Wait(ctx); err != nil {
		t.Fatal(err)
	}
	// Changing the run ID of an otherwise valid plan must prevent launch.
	opts.RunID = "foreign"
	if p, err := StartNativeProducer(ctx, opts); err == nil {
		_ = p.Close()
		t.Fatal("foreign plan accepted")
	}
}

func TestProducerEnvironmentCannotOverrideRun(t *testing.T) {
	t.Setenv("K6_VUS", "99")
	t.Setenv("ARR_LOAD_PLAN", "foreign.json")
	t.Setenv("HTTP_PROXY", "http://127.0.0.1:1")
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	p := ownedTestProducer(t, ctx, "env", func(ProducerRecord) error { return nil })
	if err := p.Wait(ctx); err != nil {
		t.Fatal("inherited override reached child", err)
	}
}

func TestProducerFailedExitDoesNotReleaseQueuedAnchor(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	p := ownedTestProducer(t, ctx, "nonzero", func(ProducerRecord) error { return nil })
	if err := p.Wait(ctx); err == nil {
		t.Fatal("expected failed child")
	}
	if _, err := p.AwaitAnchor(ctx); err == nil {
		t.Fatal("failed producer released source for fault dispatch")
	}
}
