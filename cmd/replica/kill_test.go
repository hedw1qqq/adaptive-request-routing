package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

// This helper runs the real command in a separately killable process. It has no
// simulated workload/transport/clock and is never a scientific experiment.
func TestForcedReplicaChild(t *testing.T) {
	if os.Getenv("ARR_TEST_FORCED_REPLICA") != "1" {
		return
	}
	err := run(context.Background(), []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--run-id", "synthetic_kill", "--workers", "1", "--queue", "0", "--mean", "30s", "--short", "30s"}, os.Stdout, os.Stderr)
	if err != nil {
		os.Exit(2)
	}
	os.Exit(0)
}

type listenerCapture struct {
	data  bytes.Buffer
	ready chan [2]string
	found bool
}

var listenerLine = regexp.MustCompile(`listening data=(127\.0\.0\.1:\d+) admin=(127\.0\.0\.1:\d+)\n`)

func (c *listenerCapture) Write(p []byte) (int, error) {
	if c.data.Len()+len(p) > 4096 {
		return 0, errors.New("child diagnostics exceeded limit")
	}
	n, err := c.data.Write(p)
	if !c.found && c.ready != nil {
		if match := listenerLine.FindStringSubmatch(c.data.String()); match != nil {
			c.found = true
			c.ready <- [2]string{match[1], match[2]}
		}
	}
	return n, err
}

func TestForcedReplicaTerminationPreservesRouterOutcome(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestForcedReplicaChild$")
	cmd.Env = append(os.Environ(), "ARR_TEST_FORCED_REPLICA=1")
	cmd.WaitDelay = time.Second
	physical := &listenerCapture{}
	logs := &listenerCapture{ready: make(chan [2]string, 1)}
	cmd.Stdout, cmd.Stderr = physical, logs
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	waitDone := make(chan error, 1)
	go func() { waitDone <- cmd.Wait() }()
	waited := false
	defer func() {
		if !waited {
			_ = cmd.Process.Kill()
			<-waitDone
		}
	}()
	var addresses [2]string
	select {
	case addresses = <-logs.ready:
	case err := <-waitDone:
		waited = true
		t.Fatal("child exited before readiness", err, logs.data.String())
	case <-ctx.Done():
		t.Fatal("child listener timeout")
	}
	b, err := routing.New(routing.DefaultConfig(routing.RoundRobin), []routing.Replica{{ID: "replica-1", InitiallyAvailable: true}}, routing.Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer b.Close(ctx)
	var logical bytes.Buffer
	recorder, err := observability.NewRecorder(observability.RecorderConfig{RunID: "synthetic_kill", StartedAt: time.Now(), FeedbackPenalty: 2 * time.Second, BufferCapacity: 8}, &logical, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer recorder.Close(ctx)
	h, err := router.New(router.Config{RunID: "synthetic_kill", Endpoints: []router.Endpoint{{ID: "replica-1", URL: "http://" + addresses[0]}}, Deadline: 5 * time.Second, DialTimeout: time.Second, MaxInflight: 8, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}, b, router.Options{OnTerminal: recorder.Record})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	request := httptest.NewRequest("POST", "/v1/work", strings.NewReader(`{"schema_version":1,"run_id":"synthetic_kill","request_id":"synthetic_kill:0","work_index":0,"work_class":"short"}`)).WithContext(ctx)
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	done := make(chan struct{})
	go func() { defer close(done); h.ServeHTTP(response, request) }()
	admin := &http.Client{Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true}, Timeout: time.Second}
	defer admin.CloseIdleConnections()
	executing := false
	for !executing {
		r, _ := http.NewRequestWithContext(ctx, "GET", "http://"+addresses[1]+"/metrics", nil)
		reply, err := admin.Do(r)
		if err != nil {
			t.Fatal(err)
		}
		data, readErr := io.ReadAll(io.LimitReader(reply.Body, 65537))
		_ = reply.Body.Close()
		if readErr != nil || len(data) > 65536 || reply.StatusCode != 200 {
			t.Fatal("invalid child telemetry", readErr)
		}
		executing = bytes.Contains(data, []byte(`arr_replica_executing{component="replica",replica="replica-1"} 1`))
		if !executing {
			select {
			case <-time.After(5 * time.Millisecond):
			case <-ctx.Done():
				t.Fatal("physical execution not observed")
			}
		}
	}
	if err := cmd.Process.Kill(); err != nil {
		t.Fatal(err)
	}
	killed := <-waitDone
	waited = true
	if killed == nil || ctx.Err() != nil {
		t.Fatal("expected deliberate forced termination", killed, ctx.Err())
	}
	select {
	case <-done:
	case <-ctx.Done():
		t.Fatal("router did not terminate after physical kill")
	}
	var wire contracts.ErrorResponse
	if response.Code != 502 || contracts.DecodeStrict(response.Body.Bytes(), &wire) != nil || wire.ErrorCode != "transport_error" || wire.RequestID == nil || *wire.RequestID != "synthetic_kill:0" {
		t.Fatal("kill lost client error", response.Code, response.Body.String())
	}
	if err := b.Close(ctx); err != nil || b.Snapshot().Inflight != 0 {
		t.Fatal("kill leaked reservation", err)
	}
	if err := recorder.Close(ctx); err != nil || recorder.Recorded() != 1 {
		t.Fatal("kill lost logical terminal", err, recorder.Recorded())
	}
	var boot replica.Lifecycle
	lines := bytes.Split(bytes.TrimSpace(physical.data.Bytes()), []byte{'\n'})
	if len(lines) != 1 || contracts.DecodeStrict(lines[0], &boot) != nil || boot.Validate() != nil || boot.Phase != "boot" {
		t.Fatal("forced kill fabricated a physical terminal/close", physical.data.String())
	}
	if directory := os.Getenv("ARR_FORCED_KILL_FIXTURE_DIR"); directory != "" {
		if err := os.MkdirAll(directory, 0700); err != nil {
			t.Fatal(err)
		}
		report, err := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "synthetic_forced_kill", "run_id": "synthetic_kill", "request_id": "synthetic_kill:0", "replica_id": "replica-1", "boot_id": boot.BootID, "execution_observed": true, "forced_termination_verified": true, "client_status": response.Code, "router_terminals": 1, "router_inflight": 0, "research_results": false, "physical_complete": false, "h1_eligible": false, "h2_eligible": false})
		if err != nil {
			t.Fatal(err)
		}
		for name, data := range map[string][]byte{"replica.stdout": physical.data.Bytes(), "router.jsonl": logical.Bytes(), "client-response.json": response.Body.Bytes(), "report.json": report} {
			f, err := os.OpenFile(filepath.Join(directory, name), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
			if err != nil {
				t.Fatal(err)
			}
			_, writeErr := f.Write(data)
			if err := errors.Join(writeErr, f.Close()); err != nil {
				t.Fatal(err)
			}
		}
	}
}
