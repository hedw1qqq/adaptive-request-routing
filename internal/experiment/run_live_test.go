package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestNativeRunLive(t *testing.T) {
	for _, mode := range []string{"api", "cli", "cli-cancel"} {
		t.Run(mode, func(t *testing.T) { nativeRunLive(t, mode) })
	}
}
func TestNativeMonotonicCoordinatorLive(t *testing.T) {
	for _, mode := range []string{"api", "cli", "cli-cancel"} {
		t.Run(mode, func(t *testing.T) { nativeRunLive(t, mode, true) })
	}
}
func nativeRunLive(t *testing.T, mode string, source ...bool) {
	mono := len(source) == 1 && source[0]
	if mode == "cli-cancel" && runtime.GOOS == "windows" {
		t.Skip("real SIGINT delivery uses Unix executable")
	}
	binary := os.Getenv("ARR_K6_BINARY")
	if mono {
		binary = os.Getenv("ARR_MONOTONIC_K6_BINARY")
	}
	if binary == "" {
		t.Skip("ARR_K6_BINARY not set")
	}
	r, targets, _ := nativeRunFixture(t, 1, false)
	config, err := r.Config.RoutingConfig()
	if err != nil {
		t.Fatal(err)
	}
	peers := make([]routing.Replica, len(targets))
	endpoints := make([]router.Endpoint, len(targets))
	for i, target := range targets {
		peers[i] = routing.Replica{ID: routing.ReplicaID(target.ID), InitiallyAvailable: true}
		endpoints[i] = router.Endpoint{ID: routing.ReplicaID(target.ID), URL: r.Config.Replicas.Endpoints[i].URL}
	}
	b, err := routing.New(config, peers, routing.Options{RoutingSeed: r.Config.Seeds.Routing})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = b.Close(context.Background()) })
	var terminals atomic.Int64
	h, err := router.New(router.Config{RunID: streamRun, Endpoints: endpoints, Deadline: 2 * time.Second, DialTimeout: 200 * time.Millisecond, MaxInflight: 4096, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}, b, router.Options{OnTerminal: func(router.Terminal) { terminals.Add(1) }})
	if err != nil {
		t.Fatal(err)
	}
	defer h.CloseIdleConnections()
	server := httptest.NewServer(h)
	defer server.Close()
	warmup := 1
	if mode == "cli-cancel" {
		warmup = 3
	}
	r, err = ResolveLoad(r.Config, ResolveOptions{RunID: streamRun, Endpoint: server.URL + "/v1/work", WarmupSeconds: warmup, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	exportName := "ARR_NATIVE_RUN_FIXTURE_DIR"
	if mono {
		exportName = "ARR_MONOTONIC_RUN_FIXTURE_DIR"
	}
	if export := os.Getenv(exportName); export != "" {
		root = export
		if err := os.MkdirAll(root, 0700); err != nil {
			t.Fatal(err)
		}
	}
	limit := 20 * time.Second
	if mono {
		limit = 60 * time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), limit)
	defer cancel()
	opts := NativeRunOptions{Directory: filepath.Join(root, "native-"+mode), Binary: binary, Script: filepath.Join("..", "..", "load", "workload.mjs"), Targets: targets, ArtifactBudgetBytes: 1 << 20, AdminTimeout: time.Second}
	if mono {
		ref, err := LoadMonotonicExecutableReference(binary)
		if err != nil {
			t.Fatal(err)
		}
		opts.MonotonicReference = &ref
		opts.Binary = ref.Path
		opts.Script = filepath.Join("..", "..", "load", "monotonic-bound-workload.mjs")
	}
	var receipt ExecutionReceipt
	if mode == "api" {
		receipt, err = RunNative(ctx, r, opts)
	} else {
		experimentBinary := os.Getenv("ARR_EXPERIMENT_BINARY")
		if experimentBinary == "" {
			t.Skip("ARR_EXPERIMENT_BINARY not set")
		}
		input := t.TempDir()
		resolutionPath := filepath.Join(input, "resolution.json")
		targetsPath := filepath.Join(input, "targets.json")
		for path, value := range map[string]any{resolutionPath: r, targetsPath: targets} {
			raw, _ := json.Marshal(value)
			if err := os.WriteFile(path, raw, 0600); err != nil {
				t.Fatal(err)
			}
		}
		binaryFlag := "--k6"
		timeout := "15s"
		if mono {
			binaryFlag = "--monotonic-k6"
			binary = opts.Binary
			timeout = "45s"
		}
		command := exec.CommandContext(ctx, experimentBinary, "run-native", "--resolution", resolutionPath, "--admin-targets", targetsPath, "--output", opts.Directory, binaryFlag, binary, "--script", opts.Script, "--purpose", "functional", "--timeout", timeout, "--artifact-budget-bytes", "1048576")
		if mode == "cli-cancel" {
			nativeCancelCLI(t, command, opts.Directory, mono)
			return
		}
		output, commandErr := command.CombinedOutput()
		if commandErr != nil {
			t.Fatal("actual CLI", commandErr, string(output))
		}
		err = json.Unmarshal(output, &receipt)
	}
	if err != nil || receipt.Status != "completed" || !receipt.ArtifactIOSuccess || receipt.ClientEvents < 50 || receipt.ClientEvents != terminals.Load() || receipt.PhysicalComplete || receipt.H1Eligible || receipt.H2Eligible {
		t.Fatal(receipt, err, terminals.Load())
	}
	if snapshot := b.Snapshot(); snapshot.Inflight != 0 {
		t.Fatal("router did not drain", snapshot)
	}
	raw, err := os.ReadFile(filepath.Join(opts.Directory, "execution-receipt.json"))
	if err != nil {
		t.Fatal(err)
	}
	var persisted ExecutionReceipt
	if json.Unmarshal(raw, &persisted) != nil || persisted.ClientEvents != receipt.ClientEvents || persisted.Status != "completed" {
		t.Fatal(string(raw))
	}
	t.Logf("actual native run: clients=%d router terminals=%d, payloads=%d, precision/physical seal unavailable", receipt.ClientEvents, terminals.Load(), len(receipt.ArtifactSHA256))
}

func nativeCancelCLI(t *testing.T, command *exec.Cmd, directory string, mono ...bool) {
	t.Helper()
	var output bytes.Buffer
	command.Stdout, command.Stderr = &output, &output
	if err := command.Start(); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	watchTimeout := 8 * time.Second
	if len(mono) == 1 && mono[0] {
		watchTimeout = 30 * time.Second
	}
	deadline := time.Now().Add(watchTimeout)
	for {
		if _, err := os.Stat(filepath.Join(directory, func() string {
			if len(mono) == 1 && mono[0] {
				return "producer-monotonic-binding.json"
			}
			return "producer-binding.json"
		}())); err == nil {
			break
		}
		select {
		case err := <-done:
			t.Fatal("CLI exited before live cancellation", err, output.String())
		default:
		}
		if time.Now().After(deadline) {
			_ = command.Process.Kill()
			<-done
			t.Fatal("missing binding before CLI interrupt", output.String())
		}
		time.Sleep(5 * time.Millisecond)
	}
	if err := command.Process.Signal(os.Interrupt); err != nil {
		_ = command.Process.Kill()
		<-done
		t.Fatal(err)
	}
	select {
	case err := <-done:
		var exit *exec.ExitError
		if !errors.As(err, &exit) || exit.ExitCode() != 1 {
			t.Fatal("interrupt did not return nonzero", err, output.String())
		}
	case <-time.After(watchTimeout):
		_ = command.Process.Kill()
		<-done
		t.Fatal("CLI interrupt failed to join", output.String())
	}
	raw, err := os.ReadFile(filepath.Join(directory, "execution-receipt.json"))
	var receipt ExecutionReceipt
	if err != nil || json.Unmarshal(raw, &receipt) != nil || receipt.Status != "aborted" || receipt.FailureReason == nil || *receipt.FailureReason != "parent_canceled" || !receipt.ArtifactIOSuccess {
		t.Fatal("missing aborted CLI receipt", err, string(raw), output.String())
	}
	if receipt.ResearchResults || receipt.H1Eligible || receipt.H2Eligible || receipt.MeasurementCompletionVerified {
		t.Fatal("interrupted run claimed eligibility", receipt)
	}
	t.Log("actual SIGINT: CLI nonzero, owned native producer joined, partial aborted receipt retained")
}
