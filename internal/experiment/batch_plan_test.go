package experiment

import (
	"reflect"
	"testing"
)

func batchLimitsFixture() BatchLimits {
	return BatchLimits{RunTimeoutMS: 600000, CleanupTimeoutMS: 30000, PerRunArtifactBytes: 1 << 20, WallBudgetMS: 10 * 60 * 60 * 1000, ArtifactBudgetBytes: 100 << 20}
}

func TestPreparedBatchKeepsWholeCanonicalGroupsAndIsImmutable(t *testing.T) {
	c := commonTemplate(t)
	selections := []BatchSelection{{CellKey: "delay/E01", Block: 2001}, {CellKey: "delay/E01", Block: 2006}}
	b, err := NewPreparedBatch(canonicalOptions(), map[string]Config{"delay": c}, selections, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	s := b.Schedule()
	if len(s.Blocks) != 2 || s.Runs != 12 || s.WorstRunAttempts != 24 || s.ExecutionAuthorized || s.ResearchResults {
		t.Fatal(s)
	}
	if s.WorstWallMS != 24*720000 || s.WorstArtifactBytes != 24*(1<<20)+s.MetadataReserveBytes {
		t.Fatal("retry/teardown/cooldown budget omitted", s)
	}
	for _, block := range s.Blocks {
		want := 4
		if block.Selection.Block == 2001 {
			want = 8
		}
		if len(block.Jobs) != want {
			t.Fatal("paired block truncated", block)
		}
		age, noAge := false, false
		for pos, job := range block.Jobs {
			if job.Position != pos {
				t.Fatal("canonical method order lost")
			}
			age = age || job.Algorithm == "p2c_dae" && job.Variant == "default"
			noAge = noAge || job.Algorithm == "p2c_dae" && job.Variant == "no_age"
		}
		if !age || !noAge {
			t.Fatal("causal comparator missing")
		}
	}
	reverse := []BatchSelection{selections[1], selections[0]}
	other, err := NewPreparedBatch(canonicalOptions(), map[string]Config{"delay": c}, reverse, batchLimitsFixture())
	if err != nil || !reflect.DeepEqual(s, other.Schedule()) {
		t.Fatal("selection order changed canonical order", err)
	}
	selections[0].CellKey = "mutated"
	c.Arrivals.Stages[0].RateRPS = 1
	s.Blocks[0].Jobs[0].Seeds.Workload = 0
	s.TemplateSHA256["delay"] = "mutated"
	if reflect.DeepEqual(s, b.Schedule()) {
		t.Fatal("caller mutated cached schedule")
	}
	first, err := b.Resolve(0, 0, "batch_first")
	if err != nil {
		t.Fatal(err)
	}
	repeat, err := b.Resolve(0, 0, "batch_repeat")
	if err != nil {
		t.Fatal(err)
	}
	if first.LoadPlan.RunID == repeat.LoadPlan.RunID || !reflect.DeepEqual(first.Job, repeat.Job) || !reflect.DeepEqual(first.Config, repeat.Config) {
		t.Fatal("repeat changed treatment or seeds")
	}
}

func TestPreparedBatchBudgetAndSelectionGuards(t *testing.T) {
	c := commonTemplate(t)
	selection := []BatchSelection{{CellKey: "delay/E01", Block: 2006}}
	good := batchLimitsFixture()
	for _, change := range []func(*BatchLimits){
		func(l *BatchLimits) { l.WallBudgetMS = 1 }, func(l *BatchLimits) { l.ArtifactBudgetBytes = 1 },
		func(l *BatchLimits) { l.RunTimeoutMS = 300000 }, func(l *BatchLimits) { l.CleanupTimeoutMS = 0 },
		func(l *BatchLimits) { l.PerRunArtifactBytes = 1 },
	} {
		bad := good
		change(&bad)
		if _, err := NewPreparedBatch(canonicalOptions(), map[string]Config{"delay": c}, selection, bad); err == nil {
			t.Fatal("invalid budget accepted", bad)
		}
	}
	for _, bad := range [][]BatchSelection{nil, {{CellKey: "delay/E01", Block: 2000}}, {selection[0], selection[0]}, {{CellKey: "cpu/E01", Block: 2001}}} {
		if _, err := NewPreparedBatch(canonicalOptions(), map[string]Config{"delay": c}, bad, good); err == nil {
			t.Fatal("invalid selection accepted", bad)
		}
	}
}
