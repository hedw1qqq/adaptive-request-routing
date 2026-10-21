package experiment

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// Only metadata is exported. Python adds explicitly synthetic closed streams.
func TestAnalysisBatchFixtureExport(t *testing.T) {
	base := os.Getenv("ARR_ANALYSIS_BATCH_FIXTURE_DIR")
	if base == "" {
		t.Skip("ARR_ANALYSIS_BATCH_FIXTURE_DIR not set")
	}
	if err := os.Mkdir(base, 0700); err != nil {
		t.Fatal(err)
	}
	options := canonicalOptions()
	options.CooldownSeconds = 0
	template := commonTemplate(t)
	template.Arrivals.ReferenceCapacityRPS = 2
	write := func(path string, value any) string {
		t.Helper()
		raw, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		raw = append(raw, '\n')
		if err := os.WriteFile(path, raw, 0600); err != nil {
			t.Fatal(err)
		}
		digest := sha256.Sum256(raw)
		return hex.EncodeToString(digest[:])
	}
	for _, scenario := range []string{"E01", "E05a"} {
		batch, err := NewPreparedBatch(options, map[string]Config{"delay": template},
			[]BatchSelection{{CellKey: "delay/" + scenario, Block: 2006}}, batchLimitsFixture())
		if err != nil {
			t.Fatal(err)
		}
		invoke := syntheticBatchInvoke(t, nil)
		ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
		receipt, err := RunPreparedBatch(ctx, batch, BatchRuntimeOptions{
			Directory: filepath.Join(base, scenario), BatchID: "synthetic_analysis_" + scenario, Purpose: "functional",
			Invoke: func(ctx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
				result, err := invoke(ctx, a)
				if err != nil {
					return result, err
				}
				for name, value := range map[string]any{"resolution.json": a.Resolution, "resolved-config.json": a.Resolution.Config, "load-plan.json": a.Resolution.LoadPlan} {
					result.ArtifactSHA256[name] = write(filepath.Join(a.Directory, name), value)
				}
				write(filepath.Join(a.Directory, "execution-receipt.json"), result)
				return result, nil
			},
			Verify: func(_ context.Context, a BatchAssignment, _ ComposeExecutionReceipt, _ error) (BatchVerdict, error) {
				if scenario == "E05a" && a.Attempt == 1 && a.JobIndex == 1 {
					return BatchVerdict{Kind: "external_invalid", Reason: "synthetic_analysis_repeat"}, nil
				}
				return BatchVerdict{Kind: "observed"}, nil
			},
		})
		cancel()
		if err != nil || receipt.Status != "completed" {
			t.Fatal(receipt, err)
		}
		want := 4
		if scenario == "E05a" {
			want = 7
		}
		if receipt.RunsAttempted != want {
			t.Fatal(receipt)
		}
	}
	batch, err := NewPreparedBatch(options, map[string]Config{"delay": template},
		[]BatchSelection{{CellKey: "delay/E01", Block: 2007}}, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	factory := func(path string, budget, reserve int64) (*runArtifacts, error) {
		owner, err := newRunArtifactsWithReserve(path, budget, reserve)
		cancel()
		return owner, err
	}
	receipt, err := runBatchWithArtifacts(ctx, batch, BatchRuntimeOptions{
		Directory: filepath.Join(base, "E01-aborted"), BatchID: "synthetic_analysis_aborted", Purpose: "functional",
		Invoke: func(context.Context, BatchAssignment) (ComposeExecutionReceipt, error) {
			t.Fatal("canceled fixture dispatched")
			return ComposeExecutionReceipt{}, nil
		},
	}, factory)
	cancel()
	if err == nil || receipt.Status != "aborted" || receipt.RunsAttempted != 0 {
		t.Fatal(receipt, err)
	}
}
