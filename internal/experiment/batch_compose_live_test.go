package experiment

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestFunctionalBatchComposeLive(t *testing.T) {
	functionalBatchComposeLive(t, false)
}

func TestFunctionalMonotonicBatchComposeLive(t *testing.T) {
	functionalBatchComposeLive(t, true)
}

func functionalBatchComposeLive(t *testing.T, monotonic bool) {
	rootName := "ARR_BATCH_COMPOSE_FIXTURE_DIR"
	bindingName := "producer-binding.json"
	if monotonic {
		rootName, bindingName = "ARR_MONOTONIC_BATCH_COMPOSE_FIXTURE_DIR", "producer-monotonic-binding.json"
	}
	root := os.Getenv(rootName)
	if root == "" {
		t.Skip("ARR_BATCH_COMPOSE_FIXTURE_DIR not set")
	}
	mode := os.Getenv("ARR_BATCH_COMPOSE_MODE")
	if mode != "" && mode != "interrupt" && mode != "cli" && mode != "cli-interrupt" {
		t.Fatal("unsupported fixture mode")
	}
	if mode == "cli-interrupt" && runtime.GOOS == "windows" {
		t.Skip("actual SIGINT requires Unix executable")
	}
	source, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	_, deployment := deploymentFixture(t)
	raw, err := os.ReadFile(filepath.Join(source, "infra", "images.lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var lock struct {
		Images map[string]struct{ Reference string }
	}
	if err := json.Unmarshal(raw, &lock); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	defer cancel()
	contextName, err := exec.CommandContext(ctx, "docker", "context", "show").Output()
	if err != nil {
		t.Fatal(err)
	}
	o := ComposeBatchOptions{SourceRoot: source, AppImage: os.Getenv("ARR_COMPOSE_APP_IMAGE"), Images: ComposeImages{Generator: lock.Images["k6"].Reference, Prometheus: lock.Images["prometheus"].Reference, Grafana: lock.Images["grafana"].Reference}, Context: strings.TrimSpace(string(contextName)), AuxiliaryResources: deployment.AuxiliaryResources, AppUID: 65532, AppGID: 65532, AdminTimeout: time.Second, DockerTimeout: 5 * time.Second}
	if monotonic {
		reference, err := LoadMonotonicExecutableReference(os.Getenv("ARR_MONOTONIC_K6_BINARY"))
		if err != nil {
			t.Fatal(err)
		}
		o.MonotonicReference = &reference
	}
	if os.Getuid() > 0 && os.Getgid() > 0 {
		o.AppUID, o.AppGID = os.Getuid(), os.Getgid()
	}
	runs := []LoadResolution{shortBatchResolution(t, "fixture_one"), shortBatchResolution(t, "fixture_two")}
	for i := range runs {
		c := runs[i].Config
		c.Resources.Router.CPUs, c.Resources.Replica.CPUs, c.Resources.Generator.CPUs = "0", "0", "0"
		c.Arrivals.PreallocatedVUs, c.Arrivals.MaxVUs = 16, 16
		if (mode == "interrupt" || mode == "cli-interrupt") && i == 1 {
			c.Arrivals.Stages[0].DurationS = 20
			c.Events = []ConfigEvent{{OffsetS: 12, EventID: "fixture-pending", Type: "state", ReplicaIDs: []string{"replica-4"}, State: &FaultState{ServiceMultiplier: 2, Available: true}}}
		}
		runs[i], err = ResolveLoad(c, ResolveOptions{RunID: runs[i].LoadPlan.RunID, Endpoint: runs[i].LoadPlan.Endpoint, WarmupSeconds: 1, DrainSeconds: 5})
		if err != nil {
			t.Fatal(err)
		}
	}
	limits := BatchLimits{RunTimeoutMS: 300000, CleanupTimeoutMS: 180000, PerRunArtifactBytes: 64 << 20, WallBudgetMS: 3600000, ArtifactBudgetBytes: 300 << 20}
	b, err := NewFunctionalBatch([][]LoadResolution{runs}, 0, limits)
	if err != nil {
		t.Fatal(err)
	}
	owned := ComposeBatchInvoke(o)
	invoke := func(runCtx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
		watchCtx, stopWatch := context.WithCancel(runCtx)
		defer stopWatch()
		done := make(chan struct{})
		if mode == "interrupt" && a.JobIndex == 1 {
			go func() {
				defer close(done)
				tick := time.NewTicker(50 * time.Millisecond)
				defer tick.Stop()
				for {
					select {
					case <-watchCtx.Done():
						return
					case <-tick.C:
						_, bindingErr := os.Stat(filepath.Join(a.Directory, bindingName))
						clients, clientErr := os.Stat(filepath.Join(a.Directory, "client-events.jsonl"))
						if bindingErr == nil && clientErr == nil && clients.Size() > 0 {
							cancel()
							return
						}
					}
				}
			}()
		} else {
			close(done)
		}
		r, e := owned(runCtx, a)
		stopWatch()
		<-done
		return r, e
	}
	var r BatchReceipt
	if mode == "cli" || mode == "cli-interrupt" {
		r, err = batchCLILive(t, b, root, o, mode == "cli-interrupt")
	} else {
		r, err = RunFunctionalBatch(ctx, b, BatchRuntimeOptions{Directory: root, BatchID: "owned_functional_fixture", Purpose: "functional", Invoke: invoke, MonotonicReference: o.MonotonicReference})
	}
	if r.RunsAttempted != 2 || r.ExternalInvalidAttempts != 0 || !r.ArtifactIOSuccess || r.ResearchResults || r.H1Eligible || r.H2Eligible {
		t.Fatal(r, err)
	}
	if mode == "interrupt" || mode == "cli-interrupt" {
		if err == nil || r.Status != "aborted" || r.BlocksObserved != 0 {
			t.Fatal(r, err)
		}
	} else if err != nil || r.Status != "completed" || r.BlocksObserved != 1 {
		t.Fatal(r, err)
	}
	t.Logf("actual owned batch mode=%s runs=%d status=%s; no scientific seal", mode, r.RunsAttempted, r.Status)
}

func batchCLILive(t *testing.T, b *FunctionalBatch, root string, o ComposeBatchOptions, interrupt bool) (BatchReceipt, error) {
	t.Helper()
	binary := os.Getenv("ARR_BATCH_EXPERIMENT_BINARY")
	if binary == "" {
		t.Fatal("compiled batch binary required")
	}
	input := root + ".cli-inputs"
	if err := os.Mkdir(input, 0700); err != nil {
		t.Fatal(err)
	}
	write := func(name string, value any) string {
		path := filepath.Join(input, name)
		f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			t.Fatal(err)
		}
		err = json.NewEncoder(f).Encode(value)
		closeErr := f.Close()
		if err != nil || closeErr != nil {
			t.Fatal(err, closeErr)
		}
		return path
	}
	s := b.Schedule()
	limits := write("limits.json", s.Limits)
	expected := write("schedule.json", s)
	args := []string{"run-batch", "--limits", limits, "--expected-schedule", expected, "--output", root, "--batch-id", "owned_functional_fixture", "--purpose", "functional", "--timeout", "1h", "--source-root", o.SourceRoot, "--context", o.Context, "--app-image", o.AppImage, "--aux-cpus", o.AuxiliaryResources.CPUs}
	if o.MonotonicReference != nil {
		args = append(args, "--monotonic-k6", o.MonotonicReference.Path)
	}
	for i, r := range s.Blocks[0].FunctionalRuns {
		args = append(args, "--fixture-resolution", write(fmt.Sprintf("resolution-%d.json", i), r))
	}
	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Minute)
	defer cancel()
	command := exec.CommandContext(ctx, binary, args...)
	out, stderr := &boundedDockerOutput{limit: maxDockerStdout, cancel: cancel}, &boundedDockerOutput{limit: maxDockerStderr, cancel: cancel}
	command.Stdout, command.Stderr, command.WaitDelay = out, stderr, time.Second
	if err := command.Start(); err != nil {
		t.Fatal(err)
	}
	watchDone := make(chan error, 1)
	if interrupt {
		go func() {
			tick := time.NewTicker(50 * time.Millisecond)
			defer tick.Stop()
			for {
				select {
				case <-ctx.Done():
					watchDone <- ctx.Err()
					return
				case <-tick.C:
					raw, err := os.ReadFile(filepath.Join(root, "batch-ledger.jsonl"))
					if err != nil {
						continue
					}
					for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
						var row batchLedgerRow
						if json.Unmarshal([]byte(line), &row) != nil || row.Phase != "assigned" || row.JobIndex != 1 || row.Assignment == nil {
							continue
						}
						directory := row.Assignment.Directory
						bindingName := "producer-binding.json"
						if o.MonotonicReference != nil {
							bindingName = "producer-monotonic-binding.json"
						}
						_, bindingErr := os.Stat(filepath.Join(directory, bindingName))
						clients, clientErr := os.Stat(filepath.Join(directory, "client-events.jsonl"))
						if bindingErr == nil && clientErr == nil && clients.Size() > 0 {
							watchDone <- command.Process.Signal(os.Interrupt)
							return
						}
					}
				}
			}
		}()
	} else {
		watchDone <- nil
	}
	err := command.Wait()
	cancel()
	watchErr := <-watchDone
	if out.overflow || stderr.overflow {
		t.Fatal("batch CLI output exceeded bound")
	}
	if e := os.WriteFile(filepath.Join(input, "cli.stdout"), out.buffer.Bytes(), 0600); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(input, "cli.stderr"), stderr.buffer.Bytes(), 0600); e != nil {
		t.Fatal(e)
	}
	if watchErr != nil {
		t.Fatal("batch CLI SIGINT observer", watchErr, "CLI:", stderr.buffer.String())
	}
	var receipt BatchReceipt
	if json.Unmarshal(out.buffer.Bytes(), &receipt) != nil {
		t.Fatal("missing CLI receipt", err, stderr.buffer.String())
	}
	if err != nil && !interrupt {
		t.Log(stderr.buffer.String())
	}
	return receipt, err
}
