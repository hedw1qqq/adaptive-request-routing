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
	"strings"
	"testing"
	"time"
)

func TestRunComposeLive(t *testing.T) {
	root, image := os.Getenv("ARR_COMPOSE_RUN_FIXTURE_DIR"), os.Getenv("ARR_COMPOSE_APP_IMAGE")
	if root == "" {
		t.Skip("ARR_COMPOSE_RUN_FIXTURE_DIR not set")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	mode := os.Getenv("ARR_COMPOSE_RUN_MODE")
	if mode != "" && mode != "faults" && mode != "interrupt" {
		t.Fatal("unsupported fixture mode")
	}
	c, o := deploymentFixture(t)
	o.Directory = root
	o.AppImage = image
	o.Lifetime = 5 * time.Minute
	var err error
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
	if mode == "faults" || mode == "interrupt" {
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
	ports := make([]uint16, c.Replicas.Count+5)
	for i := range ports {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		ports[i] = uint16(l.Addr().(*net.TCPAddr).Port)
		_ = l.Close()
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
					_, bindingErr := os.Stat(filepath.Join(root, "producer-binding.json"))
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
	receipt, err := RunCompose(ctx, r, ComposeRunOptions{Deployment: o, Context: strings.TrimSpace(string(contextName)), Purpose: "functional", ArtifactBudgetBytes: 64 << 20, AdminTimeout: time.Second, DockerTimeout: 5 * time.Second, CleanupTimeout: 3 * time.Minute})
	cancel()
	<-watchDone
	if mode == "interrupt" {
		if err == nil || receipt.Status != "aborted" || !receipt.CleanupVerified || receipt.ResearchResults || receipt.H1Eligible || receipt.H2Eligible {
			t.Fatal("interrupted execution not safely retained", err, receipt)
		}
		t.Log("actual parent interruption: tasks joined, partial receipt retained, cleanup verified")
		return
	}
	if err != nil {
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
