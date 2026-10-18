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

// Export actual Go executor/plan DTOs for the independent Python batch auditor.
// The callback is synthetic: it creates no service, request, or research data.
func TestBatchAuditCanonicalFixtureExport(t *testing.T) {
	base := os.Getenv("ARR_BATCH_AUDIT_FIXTURE_DIR")
	if base == "" {
		t.Skip("ARR_BATCH_AUDIT_FIXTURE_DIR not set")
	}
	if err := os.Mkdir(base, 0700); err != nil {
		t.Fatal(err)
	}
	options := canonicalOptions()
	options.CooldownSeconds = 0
	plan, err := BuildPlan(options)
	if err != nil {
		t.Fatal(err)
	}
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
		hash := sha256.Sum256(raw)
		return hex.EncodeToString(hash[:])
	}
	write(filepath.Join(base, "plan.json"), plan)
	batch := runtimeBatchFixture(t)
	invoke := syntheticBatchInvoke(t, nil)
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	receipt, err := RunPreparedBatch(ctx, batch, BatchRuntimeOptions{
		Directory: filepath.Join(base, "canonical-repeat"), BatchID: "synthetic_canonical_repeat", Purpose: "functional",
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
			if a.Attempt == 1 && a.JobIndex == 1 {
				return BatchVerdict{Kind: "external_invalid", Reason: "synthetic_external_fixture"}, nil
			}
			return BatchVerdict{Kind: "observed"}, nil
		},
	})
	if err != nil || receipt.Status != "completed" || receipt.RunsAttempted != 6 || receipt.ExternalInvalidAttempts != 1 {
		t.Fatal(receipt, err)
	}
	for _, pilot := range []bool{false, true} {
		name := "registration-default"
		if pilot {
			name = "registration-pilot"
		}
		directory := filepath.Join(base, name)
		if err := os.Mkdir(directory, 0700); err != nil {
			t.Fatal(err)
		}
		path, _ := writeRegistrationFixture(t, pilot)
		verified, err := LoadRegistration(path)
		if err != nil {
			t.Fatal(err)
		}
		prepared, err := NewPreparedBatch(verified.Options(), map[string]Config{"delay": commonTemplate(t)},
			[]BatchSelection{{CellKey: "delay/E01", Block: 2006}}, batchLimitsFixture())
		if err != nil {
			t.Fatal(err)
		}
		write(filepath.Join(directory, "batch-inputs.json"), json.RawMessage(prepared.batchInputsJSON()))
		write(filepath.Join(directory, "batch-schedule.json"), prepared.Schedule())
		if pilot {
			references := filepath.Join(directory, "references")
			if err := os.Mkdir(references, 0700); err != nil {
				t.Fatal(err)
			}
			for _, name := range []string{"selection.json", "raw.jsonl"} {
				raw, err := os.ReadFile(filepath.Join(filepath.Dir(path), name))
				if err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(filepath.Join(references, name), raw, 0600); err != nil {
					t.Fatal(err)
				}
			}
		}
		// Cancellation after artifact creation exports a real zero-dispatch
		// receipt/schedule/capture without waiting through registered cooldown.
		registeredCtx, stop := context.WithTimeout(context.Background(), time.Minute)
		factory := func(path string, budget, reserve int64) (*runArtifacts, error) {
			owner, err := newRunArtifactsWithReserve(path, budget, reserve)
			stop()
			return owner, err
		}
		aborted, runErr := runBatchWithArtifacts(registeredCtx, prepared, BatchRuntimeOptions{
			Directory: filepath.Join(base, name+"-batch"), BatchID: "synthetic_registered_cancel", Purpose: "functional",
			Invoke: func(context.Context, BatchAssignment) (ComposeExecutionReceipt, error) {
				t.Fatal("canceled fixture dispatched")
				return ComposeExecutionReceipt{}, nil
			},
		}, factory)
		stop()
		if runErr == nil || aborted.Status != "aborted" || aborted.RunsAttempted != 0 {
			t.Fatal(aborted, runErr)
		}
	}
	t.Log("synthetic Go canonical plan/executor metadata exported; no service or research data")
}
