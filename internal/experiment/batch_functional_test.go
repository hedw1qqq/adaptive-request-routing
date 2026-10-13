package experiment

import (
	"context"
	"path/filepath"
	"testing"
	"time"
)

func shortBatchResolution(t *testing.T, id string) LoadResolution {
	t.Helper()
	c := commonTemplate(t)
	c.Arrivals.StartRateRPS = new(int)
	*c.Arrivals.StartRateRPS = 30
	c.Arrivals.Stages = []ArrivalStage{{DurationS: 3, RateRPS: 30, Transition: "hold"}}
	c.Events = []ConfigEvent{}
	r, err := ResolveLoad(c, ResolveOptions{RunID: id, Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func TestFunctionalBatchIsSeparateImmutableAndUsesSerialExecutor(t *testing.T) {
	blocks := [][]LoadResolution{{shortBatchResolution(t, "fixture_one"), shortBatchResolution(t, "fixture_two")}}
	b, err := NewFunctionalBatch(blocks, 0, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	s := b.Schedule()
	if s.Kind != "functional_fixture_batch_schedule" || s.Runs != 2 || s.WorstRunAttempts != 4 || s.ExecutionAuthorized || s.ResearchResults || len(s.Blocks[0].Jobs) != 0 || len(s.Blocks[0].FunctionalRuns) != 2 {
		t.Fatal(s)
	}
	blocks[0][0].Config.Workload.MeanServiceMS = 999
	s.Blocks[0].FunctionalRuns[0].Config.Workload.MeanServiceMS = 999
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	count := 0
	r, err := RunFunctionalBatch(ctx, b, BatchRuntimeOptions{Directory: filepath.Join(t.TempDir(), "batch"), BatchID: "synthetic_fixture", Purpose: "functional", Invoke: syntheticBatchInvoke(t, func(a BatchAssignment) {
		if a.CanonicalJob != nil || a.Resolution.Config.Workload.MeanServiceMS == 999 {
			t.Fatal("fixture became canonical or caller mutation leaked")
		}
		if a.JobIndex != count {
			t.Fatal("order changed")
		}
		count++
	})})
	if err != nil || r.RunsAttempted != 2 || r.BlocksObserved != 1 || r.ResearchResults {
		t.Fatal(r, err)
	}
}

func TestFunctionalBatchRejectsCanonicalDurationAndInsufficientBudgets(t *testing.T) {
	r := shortBatchResolution(t, "fixture")
	for _, mode := range []string{"long", "wall", "storage", "cooldown", "empty"} {
		t.Run(mode, func(t *testing.T) {
			limits := batchLimitsFixture()
			blocks := [][]LoadResolution{{r}}
			cooldown := 0
			switch mode {
			case "long":
				c := commonTemplate(t)
				long, e := ResolveLoad(c, ResolveOptions{RunID: "canonical", Endpoint: r.LoadPlan.Endpoint, WarmupSeconds: 1, DrainSeconds: 5})
				if e != nil {
					t.Fatal(e)
				}
				blocks[0][0] = long
			case "wall":
				limits.WallBudgetMS = 1
			case "storage":
				limits.ArtifactBudgetBytes = 64 << 10
			case "cooldown":
				cooldown = -1
			case "empty":
				blocks = [][]LoadResolution{{}}
			}
			if _, err := NewFunctionalBatch(blocks, cooldown, limits); err == nil {
				t.Fatal("invalid fixture accepted", mode)
			}
		})
	}
}

func TestFunctionalBatchCancellationDuringCooldownStopsNextDispatch(t *testing.T) {
	b, err := NewFunctionalBatch([][]LoadResolution{{shortBatchResolution(t, "one"), shortBatchResolution(t, "two")}}, 60, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	done := make(chan struct{})
	invoke := syntheticBatchInvoke(t, nil)
	r, err := RunFunctionalBatch(ctx, b, BatchRuntimeOptions{Directory: filepath.Join(t.TempDir(), "batch"), BatchID: "cancel_cooldown", Purpose: "functional", Invoke: invoke, Verify: func(context.Context, BatchAssignment, ComposeExecutionReceipt, error) (BatchVerdict, error) {
		go func() { defer close(done); time.Sleep(20 * time.Millisecond); cancel() }()
		return BatchVerdict{Kind: "observed"}, nil
	}})
	<-done
	if err == nil || r.Status != "aborted" || r.RunsAttempted != 1 || r.BlocksObserved != 0 {
		t.Fatal("dispatched after canceled cooldown", r, err)
	}
}
