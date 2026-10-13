package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func runtimeBatchFixture(t *testing.T) *PreparedBatch {
	t.Helper()
	opts := canonicalOptions()
	opts.CooldownSeconds = 0
	b, err := NewPreparedBatch(opts, map[string]Config{"delay": commonTemplate(t)}, []BatchSelection{{CellKey: "delay/E01", Block: 2006}}, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	return b
}

// Synthetic callback writes a serialized functional receipt; no Docker or
// scientific observations are produced by these executor control tests.
func syntheticBatchInvoke(t *testing.T, before func(BatchAssignment)) BatchInvoke {
	t.Helper()
	return func(ctx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
		if before != nil {
			before(a)
		}
		if err := os.Mkdir(a.Directory, 0700); err != nil {
			return ComposeExecutionReceipt{}, err
		}
		origin := "2026-10-12T00:00:00Z"
		relation := "after_conditional_upper"
		r := ComposeExecutionReceipt{ExecutionReceipt: ExecutionReceipt{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_compose_functional_execution", RunID: a.RunID, Status: "completed", StartUTC: origin, EndUTC: origin, EstimatedMeasurementOriginUTC: &origin, MeasurementDurationMS: 300000, ObservedCompletionRelation: &relation, ArtifactSHA256: map[string]string{}, ArtifactIOSuccess: true}, Project: a.Project, CleanupVerified: true, SettingsRequestsVerified: true, ReadinessVerified: true}
		raw, _ := json.Marshal(r)
		if err := os.WriteFile(filepath.Join(a.Directory, "execution-receipt.json"), raw, 0600); err != nil {
			return r, err
		}
		return r, nil
	}
}

func TestBatchExecutorRepeatsWholeBlockWithFreshIDsAndDurableAssignments(t *testing.T) {
	b := runtimeBatchFixture(t)
	root := filepath.Join(t.TempDir(), "batch")
	var assignments []BatchAssignment
	invoke := syntheticBatchInvoke(t, func(a BatchAssignment) {
		value, _ := json.Marshal(a)
		var fields map[string]json.RawMessage
		_ = json.Unmarshal(value, &fields)
		var limits struct {
			RunTimeoutMS        int64 `json:"run_timeout_ms"`
			CleanupTimeoutMS    int64 `json:"cleanup_timeout_ms"`
			ArtifactBudgetBytes int64 `json:"artifact_budget_bytes"`
		}
		_ = json.Unmarshal(fields["limits"], &limits)
		want := b.Schedule().Limits
		if limits.RunTimeoutMS != want.RunTimeoutMS || limits.CleanupTimeoutMS != want.CleanupTimeoutMS || limits.ArtifactBudgetBytes != want.PerRunArtifactBytes {
			t.Fatal("assignment omits frozen run limits", limits)
		}
		rows, err := os.ReadFile(filepath.Join(root, "batch-ledger.jsonl"))
		if err != nil || !strings.Contains(string(rows), a.RunID) {
			t.Fatal("dispatch before durable assignment", err)
		}
		assignments = append(assignments, a)
	})
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	receipt, err := RunPreparedBatch(ctx, b, BatchRuntimeOptions{Directory: root, BatchID: "synthetic_batch", Purpose: "functional", Invoke: invoke, Verify: func(_ context.Context, a BatchAssignment, _ ComposeExecutionReceipt, _ error) (BatchVerdict, error) {
		if a.Attempt == 1 && a.JobIndex == 1 {
			return BatchVerdict{Kind: "external_invalid", Reason: "synthetic_external_fixture"}, nil
		}
		return BatchVerdict{Kind: "observed"}, nil
	}})
	if err != nil || receipt.Status != "completed" || receipt.RunsAttempted != 6 || receipt.BlocksObserved != 1 || receipt.ExternalInvalidAttempts != 1 || receipt.ResearchResults {
		t.Fatal(receipt, err)
	}
	seen := map[string]bool{}
	for _, a := range assignments {
		if seen[a.RunID] || seen[a.Project] {
			t.Fatal("identity reused")
		}
		seen[a.RunID] = true
		seen[a.Project] = true
	}
	if assignments[2].JobIndex != 0 || assignments[2].Attempt != 2 || !reflect.DeepEqual(assignments[0].Resolution.Config, assignments[2].Resolution.Config) {
		t.Fatal("partial repeat or changed treatment")
	}
	if _, err := os.Stat(filepath.Join(assignments[0].Directory, "execution-receipt.json")); err != nil {
		t.Fatal("first attempt erased", err)
	}
}

func TestBatchExecutorStopsAfterTwoExternalInvalidAttempts(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), BatchRuntimeOptions{Directory: filepath.Join(t.TempDir(), "batch"), BatchID: "synthetic_batch", Purpose: "functional", Invoke: syntheticBatchInvoke(t, nil), Verify: func(context.Context, BatchAssignment, ComposeExecutionReceipt, error) (BatchVerdict, error) {
		return BatchVerdict{Kind: "external_invalid", Reason: "synthetic_external_fixture"}, nil
	}})
	if !errors.Is(err, ErrBatchInvalidLimit) || r.RunsAttempted != 2 || r.ExternalInvalidAttempts != 2 || r.Status != "invalid_limit" {
		t.Fatal(r, err)
	}
}

func TestBatchExecutorCancellationAndUnresolvedCleanupDoNotRepeat(t *testing.T) {
	for _, mode := range []string{"cancel", "cleanup"} {
		t.Run(mode, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
			defer cancel()
			invoke := syntheticBatchInvoke(t, nil)
			r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), BatchRuntimeOptions{Directory: filepath.Join(t.TempDir(), "batch"), BatchID: "synthetic_batch", Purpose: "functional", Invoke: func(ctx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
				r, e := invoke(ctx, a)
				if mode == "cancel" {
					cancel()
				} else {
					r.CleanupVerified = false
					raw, _ := json.Marshal(r)
					_ = os.WriteFile(filepath.Join(a.Directory, "execution-receipt.json"), raw, 0600)
				}
				return r, e
			}, Verify: func(context.Context, BatchAssignment, ComposeExecutionReceipt, error) (BatchVerdict, error) {
				return BatchVerdict{Kind: "external_invalid", Reason: "must_not_repeat"}, nil
			}})
			if err == nil || r.RunsAttempted != 1 || r.ExternalInvalidAttempts != 0 {
				t.Fatal("unsafe repeat", r, err)
			}
		})
	}
}

func TestBatchExecutorRejectsReceiptMismatchAndUnknownFailure(t *testing.T) {
	for _, mode := range []string{"foreign", "returned_mismatch", "unknown_error", "canceled_run", "artifact_error"} {
		t.Run(mode, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
			defer cancel()
			invoke := syntheticBatchInvoke(t, nil)
			verifyCalls := 0
			options := BatchRuntimeOptions{Directory: filepath.Join(t.TempDir(), "batch"), BatchID: "synthetic_batch", Purpose: "functional", Invoke: func(ctx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
				r, e := invoke(ctx, a)
				switch mode {
				case "foreign":
					r.RunID = "foreign_run"
					raw, _ := json.Marshal(r)
					_ = os.WriteFile(filepath.Join(a.Directory, "execution-receipt.json"), raw, 0600)
				case "returned_mismatch":
					r.ClientEvents++
				case "unknown_error":
					e = errors.New("synthetic unknown failure")
				case "canceled_run":
					e = context.Canceled
				case "artifact_error":
					e = errors.Join(errors.New("adapter metadata write failed"), ErrRunArtifacts)
				}
				return r, e
			}}
			if mode == "canceled_run" || mode == "artifact_error" {
				options.Verify = func(context.Context, BatchAssignment, ComposeExecutionReceipt, error) (BatchVerdict, error) {
					verifyCalls++
					return BatchVerdict{Kind: "external_invalid", Reason: "must_not_repeat_canceled_run"}, nil
				}
			}
			r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), options)
			if err == nil || r.RunsAttempted != 1 || r.ExternalInvalidAttempts != 0 || verifyCalls != 0 {
				t.Fatal(r, err, verifyCalls)
			}
		})
	}
}

func TestBatchLedgerWriteFailureStopsFurtherDispatch(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	b := runtimeBatchFixture(t)
	root := filepath.Join(t.TempDir(), "batch")
	var artifacts *runArtifacts
	factory := func(directory string, budget, reserve int64) (*runArtifacts, error) {
		a, err := newRunArtifactsWithReserve(directory, budget, reserve)
		artifacts = a
		return a, err
	}
	invoke := syntheticBatchInvoke(t, func(a BatchAssignment) {
		// Close the actual descriptor after durable assignment. The subsequent
		// finished record must hit a real OS write failure, not a fake verdict.
		if err := artifacts.files["batch-ledger.jsonl"].file.Close(); err != nil {
			t.Fatal(err)
		}
	})
	r, err := runBatchWithArtifacts(ctx, b, BatchRuntimeOptions{Directory: root, BatchID: "ledger_io_failure", Purpose: "functional", Invoke: invoke}, factory)
	if !errors.Is(err, ErrRunArtifacts) || r.RunsAttempted != 1 || r.BlocksObserved != 0 || r.ArtifactIOSuccess || r.Status != "invalid" {
		t.Fatal("continued after loss of ledger durability", r, err)
	}
	rows, readErr := os.ReadFile(filepath.Join(root, "batch-ledger.jsonl"))
	if readErr != nil {
		t.Fatal(readErr)
	}
	if strings.Count(string(rows), "\"phase\":\"assigned\"") != 1 || strings.Contains(string(rows), "\"phase\":\"finished\"") {
		t.Fatal("fabricated durable completion", string(rows))
	}
}
