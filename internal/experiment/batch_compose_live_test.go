package experiment

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestFunctionalBatchComposeLive(t *testing.T) {
	root := os.Getenv("ARR_BATCH_COMPOSE_FIXTURE_DIR")
	if root == "" {
		t.Skip("ARR_BATCH_COMPOSE_FIXTURE_DIR not set")
	}
	mode := os.Getenv("ARR_BATCH_COMPOSE_MODE")
	if mode != "" && mode != "interrupt" {
		t.Fatal("unsupported fixture mode")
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
	if os.Getuid() > 0 && os.Getgid() > 0 {
		o.AppUID, o.AppGID = os.Getuid(), os.Getgid()
	}
	runs := []LoadResolution{shortBatchResolution(t, "fixture_one"), shortBatchResolution(t, "fixture_two")}
	for i := range runs {
		c := runs[i].Config
		c.Resources.Router.CPUs, c.Resources.Replica.CPUs, c.Resources.Generator.CPUs = "0", "0", "0"
		c.Arrivals.PreallocatedVUs, c.Arrivals.MaxVUs = 16, 16
		if mode == "interrupt" && i == 1 {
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
						_, bindingErr := os.Stat(filepath.Join(a.Directory, "producer-binding.json"))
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
	r, err := RunFunctionalBatch(ctx, b, BatchRuntimeOptions{Directory: root, BatchID: "owned_functional_fixture", Purpose: "functional", Invoke: invoke})
	if r.RunsAttempted != 2 || r.ExternalInvalidAttempts != 0 || !r.ArtifactIOSuccess || r.ResearchResults || r.H1Eligible || r.H2Eligible {
		t.Fatal(r, err)
	}
	if mode == "interrupt" {
		if err == nil || r.Status != "aborted" || r.BlocksObserved != 0 {
			t.Fatal(r, err)
		}
	} else if err != nil || r.Status != "completed" || r.BlocksObserved != 1 {
		t.Fatal(r, err)
	}
	t.Logf("actual owned batch mode=%s runs=%d status=%s; no scientific seal", mode, r.RunsAttempted, r.Status)
}
