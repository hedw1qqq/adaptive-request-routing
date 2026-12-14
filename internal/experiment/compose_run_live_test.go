package experiment

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestRunComposeLive(t *testing.T)          { runComposeLive(t, false) }
func TestRunMonotonicComposeLive(t *testing.T) { runComposeLive(t, true) }
func runComposeLive(t *testing.T, mono bool) {
	rootName := "ARR_COMPOSE_RUN_FIXTURE_DIR"
	if mono {
		rootName = "ARR_MONOTONIC_COMPOSE_RUN_FIXTURE_DIR"
	}
	root, image := os.Getenv(rootName), os.Getenv("ARR_COMPOSE_APP_IMAGE")
	if root == "" {
		t.Skip("ARR_COMPOSE_RUN_FIXTURE_DIR not set")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	mode := os.Getenv("ARR_COMPOSE_RUN_MODE")
	if mode != "" && mode != "pause" && mode != "faults" && mode != "interrupt" && mode != "cli" && mode != "cli-interrupt" {
		t.Fatal("unsupported fixture mode")
	}
	if mode == "cli-interrupt" && runtime.GOOS == "windows" {
		t.Skip("actual SIGINT delivery requires Unix executable")
	}
	c, o := deploymentFixture(t)
	o.Directory = root
	o.AppImage = image
	o.Lifetime = 5 * time.Minute
	var err error
	if mono {
		ref, e := LoadMonotonicExecutableReference(os.Getenv("ARR_MONOTONIC_K6_BINARY"))
		if e != nil {
			t.Fatal(e)
		}
		o.MonotonicReference = &ref
	}
	o.SourceRoot, err = filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	o.AppUID, o.AppGID = 65532, 65532
	if os.Getuid() > 0 && os.Getgid() > 0 {
		o.AppUID, o.AppGID = os.Getuid(), os.Getgid()
	}
	var nonce [6]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		t.Fatal(err)
	}
	suffix := hex.EncodeToString(nonce[:])
	o.Project = "arr-run-" + suffix
	run := "compose_run_" + suffix
	raw, err := os.ReadFile(filepath.Join(o.SourceRoot, "infra", "images.lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var lock struct {
		Images map[string]struct{ Reference string }
	}
	if json.Unmarshal(raw, &lock) != nil {
		t.Fatal("invalid image lock")
	}
	o.Images = ComposeImages{Generator: lock.Images["k6"].Reference, Prometheus: lock.Images["prometheus"].Reference, Grafana: lock.Images["grafana"].Reference}
	c.Resources.Router.CPUs, c.Resources.Replica.CPUs, c.Resources.Generator.CPUs = "0", "0", "0"
	c.Arrivals.StartRateRPS = new(int)
	*c.Arrivals.StartRateRPS = 30
	c.Arrivals.Stages = []ArrivalStage{{DurationS: 3, RateRPS: 30, Transition: "hold"}}
	c.Arrivals.PreallocatedVUs, c.Arrivals.MaxVUs = 16, 16
	c.Events = []ConfigEvent{}
	if mode == "pause" {
		o.StudyCPause = true
		// At 8 rps round robin sends replica-4 one job per 500ms.
		// A 450ms job overlaps onset and later jobs queue while paused.
		c.Algorithm, c.Policy = "round_robin", PolicyConfig{}
		c.Replicas.Workers, c.Replicas.QueueCapacity = 1, 8
		c.Workload.MeanServiceMS, c.Workload.ShortMS, c.Workload.LongMS = 450, 450, 450
		c.Arrivals.ReferenceCapacityRPS = 27
		*c.Arrivals.StartRateRPS = 8
		c.Arrivals.Stages = []ArrivalStage{{DurationS: 180, RateRPS: 8, Transition: "hold"}}
	}
	if mode == "faults" || mode == "interrupt" || mode == "cli-interrupt" {
		c.Arrivals.Stages[0].DurationS = 20
		c.Events = []ConfigEvent{
			{OffsetS: 0, EventID: "fixture-degrade", Type: "state", ReplicaIDs: []string{"replica-4"}, State: &FaultState{ServiceMultiplier: 2, Available: true}},
			{OffsetS: 2, EventID: "fixture-recover", Type: "state", ReplicaIDs: []string{"replica-4"}, State: &FaultState{ServiceMultiplier: 1, Available: true}},
			{OffsetS: 4, EventID: "fixture-stop", Type: "stop", ReplicaIDs: []string{"replica-4"}},
			{OffsetS: 12, EventID: "fixture-start", Type: "start", ReplicaIDs: []string{"replica-4"}},
		}
	}
	r, err := ResolveLoad(c, ResolveOptions{RunID: run, Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	ports, err := composeFixturePorts(c.Replicas.Count+5, net.Listen)
	if err != nil {
		t.Fatal(err)
	}
	o.ReplicaAdminPorts = ports[:c.Replicas.Count]
	o.RouterPort, o.RouterAdminPort, o.ClockPort, o.PrometheusPort, o.GrafanaPort = ports[4], ports[5], ports[6], ports[7], ports[8]
	contextName, err := exec.CommandContext(ctx, "docker", "context", "show").Output()
	if err != nil {
		t.Fatal(err)
	}
	watchDone := make(chan struct{})
	if mode == "interrupt" {
		go func() {
			defer close(watchDone)
			tick := time.NewTicker(50 * time.Millisecond)
			defer tick.Stop()
			for {
				select {
				case <-ctx.Done():
					return
				case <-tick.C:
					_, bindingErr := os.Stat(filepath.Join(root, func() string {
						if mono {
							return "producer-monotonic-binding.json"
						}
						return "producer-binding.json"
					}()))
					clients, clientsErr := os.Stat(filepath.Join(root, "client-events.jsonl"))
					if bindingErr == nil && clientsErr == nil && clients.Size() > 0 {
						cancel()
						return
					}
				}
			}
		}()
	} else {
		close(watchDone)
	}
	options := ComposeRunOptions{Deployment: o, Context: strings.TrimSpace(string(contextName)), Purpose: "functional", ArtifactBudgetBytes: 64 << 20, AdminTimeout: time.Second, DockerTimeout: 5 * time.Second, CleanupTimeout: 3 * time.Minute}
	var receipt ComposeExecutionReceipt
	if mode == "cli" || mode == "cli-interrupt" || mode == "pause" {
		receipt, err = composeCLILive(t, r, options, mode == "cli-interrupt")
	} else {
		receipt, err = RunCompose(ctx, r, options)
	}
	cancel()
	<-watchDone
	if mode == "interrupt" || mode == "cli-interrupt" {
		if err == nil || receipt.Status != "aborted" || !receipt.CleanupVerified || receipt.ResearchResults || receipt.H1Eligible || receipt.H2Eligible {
			t.Fatal("interrupted execution not safely retained", err, receipt)
		}
		t.Log("actual parent interruption: tasks joined, partial receipt retained, cleanup verified")
		return
	}
	if err != nil {
		t.Logf("deployment options: %+v; resources: %+v", o, c.Resources)
		t.Fatal("actual owned run", err, receipt.Status, receipt.FailureReason)
	}
	if receipt.Status != "completed" || !receipt.CleanupVerified || !receipt.SettingsRequestsVerified || !receipt.ReadinessVerified || receipt.ClientEvents < 80 || receipt.ResearchResults || receipt.ResourceVerified || receipt.H1Eligible || receipt.H2Eligible {
		t.Fatal(receipt)
	}
	if mode == "faults" {
		data, err := os.ReadFile(filepath.Join(root, "timeline.jsonl"))
		if err != nil {
			t.Fatal(err)
		}
		applied := 0
		for _, line := range strings.Split(strings.TrimSpace(string(data)), "\n") {
			var row TimelineEvent
			if json.Unmarshal([]byte(line), &row) != nil || row.Validate() != nil || row.Outcome != "applied" {
				t.Fatal("fault timeline not applied", line)
			}
			if row.Phase == "measurement" {
				applied++
			}
		}
		if applied != 4 {
			t.Fatal("missing state/stop/start actions", applied)
		}
	}
	t.Logf("actual owned Compose run: %d clients, all tasks joined, logs/config/timeline/binding/hashes retained", receipt.ClientEvents)
}

func composeCLILive(t *testing.T, r LoadResolution, o ComposeRunOptions, interrupt bool) (ComposeExecutionReceipt, error) {
	t.Helper()
	binary := os.Getenv("ARR_COMPOSE_EXPERIMENT_BINARY")
	if binary == "" {
		t.Fatal("compiled CLI binary required for cli fixture mode")
	}
	input := o.Deployment.Directory + ".cli-input.json"
	f, err := os.OpenFile(input, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		t.Fatal(err)
	}
	err = json.NewEncoder(f).Encode(r)
	closeErr := f.Close()
	if err != nil || closeErr != nil {
		t.Fatal(err, closeErr)
	}
	// CLI owns its five-minute deadline plus two teardown budgets. The fixture's
	// observation deadline must leave time for that cleanup even after SIGINT.
	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Minute)
	defer cancel()
	args := []string{"run-compose", "--resolution", input, "--output", o.Deployment.Directory, "--source-root", o.Deployment.SourceRoot, "--context", o.Context,
		"--app-image", o.Deployment.AppImage, "--purpose", "functional", "--aux-cpus", "0", "--timeout", "5m", "--cleanup-timeout", "3m"}
	if o.Deployment.StudyCPause {
		args = append(args, "--study-c-pause")
	}
	if o.Deployment.MonotonicReference != nil {
		args = append(args, "--monotonic-k6", o.Deployment.MonotonicReference.Path)
	}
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
					_, bindingErr := os.Stat(filepath.Join(o.Deployment.Directory, func() string {
						if o.Deployment.StudyCPause {
							args = append(args, "--study-c-pause")
						}
						if o.Deployment.MonotonicReference != nil {
							return "producer-monotonic-binding.json"
						}
						return "producer-binding.json"
					}()))
					clients, clientsErr := os.Stat(filepath.Join(o.Deployment.Directory, "client-events.jsonl"))
					if bindingErr == nil && clientsErr == nil && clients.Size() > 0 {
						watchDone <- command.Process.Signal(os.Interrupt)
						return
					}
				}
			}
		}()
	} else {
		watchDone <- nil
	}
	err = command.Wait()
	cancel()
	if watchErr := <-watchDone; watchErr != nil {
		t.Fatal("SIGINT observer", watchErr)
	}
	var receipt ComposeExecutionReceipt
	if out.overflow || stderr.overflow || json.Unmarshal(out.buffer.Bytes(), &receipt) != nil {
		t.Fatal("missing bounded CLI receipt", err, stderr.buffer.String())
	}
	if err != nil && !interrupt {
		t.Log("CLI stderr", stderr.buffer.String())
	}
	return receipt, err
}
