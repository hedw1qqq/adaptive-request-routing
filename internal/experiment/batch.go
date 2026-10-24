package experiment

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

var (
	ErrBatchExecution    = errors.New("batch: execution or ledger failure")
	ErrBatchInvalidLimit = errors.New("batch: two external-invalid attempts")
)

type BatchAssignment struct {
	BlockIndex   int            `json:"block_index"`
	Attempt      int            `json:"attempt"`
	JobIndex     int            `json:"job_index"`
	RunID        string         `json:"run_id"`
	Project      string         `json:"project"`
	Directory    string         `json:"directory"`
	Resolution   LoadResolution `json:"resolution"`
	CanonicalJob *JobResolution `json:"canonical_job"`
	Limits       BatchRunLimits `json:"limits"`
}
type BatchRunLimits struct {
	RunTimeoutMS        int64 `json:"run_timeout_ms"`
	CleanupTimeoutMS    int64 `json:"cleanup_timeout_ms"`
	ArtifactBudgetBytes int64 `json:"artifact_budget_bytes"`
}
type BatchVerdict struct {
	Kind   string `json:"kind"`
	Reason string `json:"reason"`
}
type BatchInvoke func(context.Context, BatchAssignment) (ComposeExecutionReceipt, error)
type BatchVerify func(context.Context, BatchAssignment, ComposeExecutionReceipt, error) (BatchVerdict, error)
type BatchRuntimeOptions struct {
	Directory, BatchID, Purpose string
	Invoke                      BatchInvoke
	Verify                      BatchVerify
	MonotonicReference          *MonotonicExecutableReference
}
type BatchReceipt struct {
	SchemaVersion           int               `json:"schema_version"`
	ProtocolVersion         int               `json:"protocol_version"`
	Kind                    string            `json:"kind"`
	ClockSource             string            `json:"clock_source,omitempty"`
	BatchID                 string            `json:"batch_id"`
	Status                  string            `json:"status"`
	ScheduleSHA256          string            `json:"schedule_sha256"`
	RunsAttempted           int               `json:"runs_attempted"`
	BlocksObserved          int               `json:"blocks_observed"`
	ExternalInvalidAttempts int               `json:"external_invalid_attempts"`
	FailureReason           *string           `json:"failure_reason"`
	ArtifactSHA256          map[string]string `json:"artifact_sha256"`
	ArtifactIOSuccess       bool              `json:"artifact_io_success"`
	ResearchResults         bool              `json:"research_results"`
	H1Eligible              bool              `json:"h1_eligible"`
	H2Eligible              bool              `json:"h2_eligible"`
}
type batchLedgerRow struct {
	SchemaVersion   int              `json:"schema_version"`
	ProtocolVersion int              `json:"protocol_version"`
	BatchID         string           `json:"batch_id"`
	Phase           string           `json:"phase"`
	BlockIndex      int              `json:"block_index"`
	Attempt         int              `json:"attempt"`
	JobIndex        int              `json:"job_index"`
	Assignment      *BatchAssignment `json:"assignment"`
	RunID           string           `json:"run_id"`
	Verdict         *BatchVerdict    `json:"verdict"`
	ReceiptSHA256   *string          `json:"receipt_sha256"`
	FailureReason   *string          `json:"failure_reason"`
}

type batchExecutionSource interface {
	Schedule() BatchSchedule
	resolveBatchLoad(int, int, string) (LoadResolution, *JobResolution, error)
}

func batchBlockRunCount(block BatchBlock) int {
	if len(block.FunctionalRuns) > 0 {
		return len(block.FunctionalRuns)
	}
	return len(block.Jobs)
}

// RunPreparedBatch performs functional serial orchestration. Invoke must own and
// join its run lifecycle; Verify supplies evidence-backed external exclusions.
// Neither callback nor a completed batch grants scientific eligibility.
func RunPreparedBatch(parent context.Context, b *PreparedBatch, o BatchRuntimeOptions) (receipt BatchReceipt, result error) {
	if b == nil {
		return receipt, ErrBatchExecution
	}
	return runBatch(parent, b, o)
}

func runBatch(parent context.Context, b batchExecutionSource, o BatchRuntimeOptions) (receipt BatchReceipt, result error) {
	return runBatchWithArtifacts(parent, b, o, newRunArtifactsWithReserve)
}

// Private factory isolates filesystem failure tests; callers cannot replace the
// production artifact owner through BatchRuntimeOptions or the CLI.
func runBatchWithArtifacts(parent context.Context, b batchExecutionSource, o BatchRuntimeOptions, create func(string, int64, int64) (*runArtifacts, error)) (receipt BatchReceipt, result error) {
	if _, ok := parent.Deadline(); !ok || parent.Err() != nil || b == nil || o.Invoke == nil || o.Purpose != "functional" || !validControlID(o.BatchID) {
		return receipt, ErrBatchExecution
	}
	schedule := b.Schedule()
	var inputs []byte
	if source, ok := b.(interface{ batchInputsJSON() []byte }); ok {
		inputs = source.batchInputsJSON()
		hash, size, err := preparedInputsDescriptor(inputs)
		if err != nil || hash != schedule.InputsSHA256 || size != schedule.InputsBytes {
			return receipt, ErrBatchExecution
		}
	} else if schedule.InputsSHA256 != "" || schedule.InputsBytes != 0 {
		return receipt, ErrBatchExecution
	}
	reference, err := copyRunReference(o.MonotonicReference)
	if err != nil {
		return receipt, err
	}
	ctx, cancel := context.WithTimeout(parent, time.Duration(schedule.Limits.WallBudgetMS)*time.Millisecond)
	defer cancel()
	a, err := create(o.Directory, schedule.MetadataReserveBytes, receiptReserve)
	if err != nil {
		return receipt, err
	}
	a.allowed["batch-schedule.json"], a.allowed["batch-ledger.jsonl"] = true, true
	receipt = BatchReceipt{SchemaVersion: 1, ProtocolVersion: 2, Kind: "functional_batch_execution", BatchID: o.BatchID, Status: "invalid"}
	if reference != nil {
		receipt.Kind, receipt.ClockSource = "functional_monotonic_batch_execution", monotonicProducerSource
	}
	defer func() {
		if reference != nil {
			result = errors.Join(result, reference.Check())
		}
		hashes, closeErr := a.closePayloads()
		result = errors.Join(result, closeErr, ctx.Err())
		receipt.ArtifactSHA256 = hashes
		receipt.ArtifactIOSuccess = closeErr == nil && !errors.Is(result, ErrRunArtifacts)
		if result == nil {
			receipt.Status = "completed"
		} else {
			reason := "execution_failed"
			if ctx.Err() != nil {
				receipt.Status = "aborted"
				reason = "parent_canceled"
			}
			if errors.Is(result, ErrBatchInvalidLimit) {
				receipt.Status = "invalid_limit"
				reason = "two_external_invalid_attempts"
			}
			receipt.FailureReason = &reason
		}
		if err := a.receipt(receipt); err != nil {
			result = errors.Join(result, err)
			receipt.Status = "invalid"
			receipt.ArtifactIOSuccess = false
		}
	}()
	if reference != nil {
		a.allowed["producer-reference.json"] = true
		if err := a.writeJSON("producer-reference.json", reference, true); err != nil {
			return receipt, err
		}
	}
	if inputs != nil {
		a.allowed["batch-inputs.json"] = true
		if err := a.writeJSON("batch-inputs.json", json.RawMessage(inputs), true); err != nil {
			return receipt, err
		}
	}
	if err := a.writeJSON("batch-schedule.json", schedule, true); err != nil {
		return receipt, err
	}
	raw, err := os.ReadFile(filepath.Join(a.directory, "batch-schedule.json"))
	if err != nil {
		return receipt, errors.Join(ErrRunArtifacts, err)
	}
	digest := sha256.Sum256(raw)
	receipt.ScheduleSHA256 = hex.EncodeToString(digest[:])
	if err := os.Mkdir(filepath.Join(a.directory, "runs"), 0700); err != nil {
		return receipt, errors.Join(ErrRunArtifacts, err)
	}
	record := func(row batchLedgerRow) error {
		row.SchemaVersion, row.ProtocolVersion, row.BatchID = 1, 2, o.BatchID
		raw, err := json.Marshal(row)
		limit := batchResultReserveBytes / 2
		if row.Phase == "assigned" {
			limit = batchAssignmentMaxBytes
		}
		if err != nil || len(raw)+1 > limit {
			return ErrRunArtifacts
		}
		return a.writeJSON("batch-ledger.jsonl", json.RawMessage(raw), true)
	}
	for bi, block := range schedule.Blocks {
		for attempt := 1; attempt <= batchMaxAttempts; attempt++ {
			external := false
			for ji := 0; ji < batchBlockRunCount(block); ji++ {
				if err := ctx.Err(); err != nil {
					return receipt, err
				}
				assignment, err := newBatchAssignment(b, bi, ji, attempt, a.directory, schedule.Limits)
				if err != nil {
					return receipt, err
				}
				row := batchLedgerRow{Phase: "assigned", BlockIndex: bi, Attempt: attempt, JobIndex: ji, Assignment: &assignment, RunID: assignment.RunID}
				if err := record(row); err != nil {
					return receipt, err
				}
				if err := ctx.Err(); err != nil {
					reason := "parent_canceled_before_dispatch"
					return receipt, errors.Join(err, record(batchLedgerRow{Phase: "not_attempted", BlockIndex: bi, Attempt: attempt, JobIndex: ji, RunID: assignment.RunID, FailureReason: &reason}))
				}
				runCtx, stop := context.WithTimeout(ctx, time.Duration(schedule.Limits.RunTimeoutMS)*time.Millisecond)
				returned, runErr := o.Invoke(runCtx, cloneBatchAssignment(assignment))
				runContextErr := runCtx.Err()
				if runContextErr != nil {
					runErr = errors.Join(runErr, runContextErr)
				}
				stop()
				receipt.RunsAttempted++
				stored, hash, checkErr := readBatchRunReceipt(assignment, returned, reference)
				verdict := BatchVerdict{Kind: "fatal", Reason: "unverified_execution"}
				var verifyErr error
				canceledRun := runContextErr != nil || errors.Is(runErr, context.Canceled) || errors.Is(runErr, context.DeadlineExceeded)
				if ctx.Err() == nil && !canceledRun && !errors.Is(runErr, ErrRunArtifacts) && checkErr == nil && stored.CleanupVerified && stored.ArtifactIOSuccess {
					if o.Verify != nil {
						verdict, verifyErr = o.Verify(ctx, cloneBatchAssignment(assignment), stored, runErr)
					} else if runErr == nil && stored.Status == "completed" {
						verdict = BatchVerdict{Kind: "observed"}
					}
				}
				if len(verdict.Reason) > 256 || (verdict.Kind != "observed" && verdict.Kind != "external_invalid" && verdict.Kind != "fatal") || verdict.Kind == "external_invalid" && verdict.Reason == "" {
					verdict = BatchVerdict{Kind: "fatal", Reason: "invalid_verifier_result"}
					verifyErr = ErrBatchExecution
				}
				if verifyErr != nil || checkErr != nil || ctx.Err() != nil {
					verdict = BatchVerdict{Kind: "fatal", Reason: "verification_or_context_failed"}
				}
				if verdict.Kind == "observed" && (runErr != nil || stored.Status != "completed") {
					verdict = BatchVerdict{Kind: "fatal", Reason: "failed_run_cannot_be_observed"}
				}
				row = batchLedgerRow{Phase: "finished", BlockIndex: bi, Attempt: attempt, JobIndex: ji, RunID: assignment.RunID, Verdict: &verdict, ReceiptSHA256: hash}
				if err := record(row); err != nil {
					return receipt, errors.Join(err, runErr, checkErr, verifyErr)
				}
				if verdict.Kind == "fatal" {
					return receipt, errors.Join(ErrBatchExecution, runErr, checkErr, verifyErr, ctx.Err())
				}
				if verdict.Kind == "external_invalid" {
					external = true
					receipt.ExternalInvalidAttempts++
					for pending := ji + 1; pending < batchBlockRunCount(block); pending++ {
						reason := "block_attempt_invalid"
						if err := record(batchLedgerRow{Phase: "not_attempted", BlockIndex: bi, Attempt: attempt, JobIndex: pending, FailureReason: &reason}); err != nil {
							return receipt, err
						}
					}
				}
				if err := batchCooldown(ctx, time.Duration(schedule.Plan.CooldownSeconds)*time.Second); err != nil {
					return receipt, err
				}
				if external {
					break
				}
			}
			kind := "observed"
			if external {
				kind = "external_invalid"
			}
			verdict := BatchVerdict{Kind: kind}
			if err := record(batchLedgerRow{Phase: "block_attempt_finished", BlockIndex: bi, Attempt: attempt, JobIndex: -1, Verdict: &verdict}); err != nil {
				return receipt, err
			}
			if !external {
				receipt.BlocksObserved++
				break
			}
			if attempt == batchMaxAttempts {
				return receipt, ErrBatchInvalidLimit
			}
		}
	}
	return receipt, nil
}

func newBatchAssignment(b batchExecutionSource, bi, ji, attempt int, directory string, limits BatchLimits) (BatchAssignment, error) {
	var runNonce [16]byte
	var projectNonce [6]byte
	if _, err := rand.Read(runNonce[:]); err != nil {
		return BatchAssignment{}, err
	}
	if _, err := rand.Read(projectNonce[:]); err != nil {
		return BatchAssignment{}, err
	}
	runID := "br_" + hex.EncodeToString(runNonce[:])
	load, job, err := b.resolveBatchLoad(bi, ji, runID)
	if err != nil {
		return BatchAssignment{}, err
	}
	return BatchAssignment{BlockIndex: bi, Attempt: attempt, JobIndex: ji, RunID: runID, Project: "arr-run-" + hex.EncodeToString(projectNonce[:]), Directory: filepath.Join(directory, "runs", runID), Resolution: load, CanonicalJob: job, Limits: BatchRunLimits{RunTimeoutMS: limits.RunTimeoutMS, CleanupTimeoutMS: limits.CleanupTimeoutMS, ArtifactBudgetBytes: limits.PerRunArtifactBytes}}, nil
}
func cloneBatchAssignment(a BatchAssignment) BatchAssignment {
	raw, _ := json.Marshal(a)
	var clone BatchAssignment
	_ = json.Unmarshal(raw, &clone)
	return clone
}
func batchCooldown(ctx context.Context, d time.Duration) error {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-timer.C:
		return ctx.Err()
	case <-ctx.Done():
		return ctx.Err()
	}
}
func readBatchRunReceipt(a BatchAssignment, returned ComposeExecutionReceipt, reference *MonotonicExecutableReference) (ComposeExecutionReceipt, *string, error) {
	var stored ComposeExecutionReceipt
	f, err := os.Open(filepath.Join(a.Directory, "execution-receipt.json"))
	if err != nil {
		return stored, nil, err
	}
	stat, statErr := f.Stat()
	raw, readErr := io.ReadAll(io.LimitReader(f, MaxConfigBytes+1))
	closeErr := f.Close()
	if statErr != nil || !stat.Mode().IsRegular() || readErr != nil || closeErr != nil || len(raw) > MaxConfigBytes {
		return stored, nil, ErrBatchExecution
	}
	value, err := strictJSON(raw)
	schema := "compose-execution"
	if reference != nil {
		schema = "compose-monotonic-execution"
	}
	if err != nil || schemas.Validate(schema, value) != nil || json.Unmarshal(raw, &stored) != nil || stored.RunID != a.RunID || stored.Project != a.Project {
		return stored, nil, ErrBatchExecution
	}
	if reference != nil {
		_, hash, data, err := referenceFile(filepath.Join(a.Directory, "producer-reference.json"), 64<<10, false, true)
		var child MonotonicExecutableReference
		value, decodeErr := strictJSON(data)
		if err != nil || decodeErr != nil || schemas.Validate("producer-monotonic-reference", value) != nil || json.Unmarshal(data, &child) != nil || child != *reference || stored.ArtifactSHA256["producer-reference.json"] != hash {
			return stored, nil, ErrBatchExecution
		}
	}
	x, _ := json.Marshal(stored)
	y, _ := json.Marshal(returned)
	if !bytes.Equal(x, y) {
		return stored, nil, fmt.Errorf("%w: returned and retained receipts differ", ErrBatchExecution)
	}
	digest := sha256.Sum256(raw)
	hash := hex.EncodeToString(digest[:])
	return stored, &hash, nil
}
