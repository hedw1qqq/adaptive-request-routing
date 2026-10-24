package experiment

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

// Synthetic receipts test orchestration contracts, not workload measurements.
func sdkBatchInvoke(t *testing.T, reference MonotonicExecutableReference, after func()) BatchInvoke {
	t.Helper()
	stock := syntheticBatchInvoke(t, nil)
	return func(ctx context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
		r, err := stock(ctx, a)
		if err != nil {
			return r, err
		}
		r.Kind, r.ClockSource = "owned_compose_monotonic_functional_execution", monotonicProducerSource
		data, _ := json.Marshal(reference)
		data = append(data, '\n')
		digest := sha256.Sum256(data)
		decoded, decodeErr := strictJSON(data)
		if decodeErr != nil {
			t.Fatal(decodeErr)
		}
		if err := schemas.Validate("producer-monotonic-reference", decoded); err != nil {
			t.Fatal("fixture reference schema", err)
		}
		r.ArtifactSHA256["producer-reference.json"] = hex.EncodeToString(digest[:])
		if err := os.WriteFile(filepath.Join(a.Directory, "producer-reference.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
		data, _ = json.Marshal(r)
		decoded, decodeErr = strictJSON(data)
		if decodeErr != nil {
			t.Fatal(decodeErr)
		}
		if err := schemas.Validate("compose-monotonic-execution", decoded); err != nil {
			t.Fatal("fixture receipt schema", err)
		}
		if err := os.WriteFile(filepath.Join(a.Directory, "execution-receipt.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
		if after != nil {
			after()
		}
		return r, nil
	}
}

func TestBatchSDKSourceCaptureAndStrictChildMode(t *testing.T) {
	for _, mode := range []string{"sdk", "stock-child", "foreign-reference", "sdk-in-stock", "caller-mutation"} {
		t.Run(mode, func(t *testing.T) {
			binary, _ := referenceFixture(t)
			ref, err := LoadMonotonicExecutableReference(binary)
			if err != nil {
				t.Fatal(err)
			}
			ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
			defer cancel()
			root := filepath.Join(t.TempDir(), "batch")
			o := BatchRuntimeOptions{Directory: root, BatchID: "synthetic_sdk_batch", Purpose: "functional", MonotonicReference: &ref}
			child := ref
			if mode == "foreign-reference" {
				child.SHA256 = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
			}
			o.Invoke = sdkBatchInvoke(t, child, nil)
			if mode == "caller-mutation" {
				o.Invoke = sdkBatchInvoke(t, child, func() { ref.Path = "changed-by-caller" })
			}
			if mode == "stock-child" {
				o.Invoke = syntheticBatchInvoke(t, nil)
			}
			if mode == "sdk-in-stock" {
				o.MonotonicReference = nil
			}
			r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), o)
			if mode != "sdk" && mode != "caller-mutation" {
				if err == nil || r.Status != "invalid" || r.BlocksObserved != 0 {
					t.Fatal("mixed source accepted", r, err)
				}
				return
			}
			if err != nil || r.Status != "completed" || r.Kind != "functional_monotonic_batch_execution" || r.ClockSource != monotonicProducerSource || r.ResearchResults || r.H1Eligible || r.H2Eligible {
				t.Fatal(r, err)
			}
			data, _ := os.ReadFile(filepath.Join(root, "producer-reference.json"))
			digest := sha256.Sum256(data)
			if r.ArtifactSHA256["producer-reference.json"] != hex.EncodeToString(digest[:]) {
				t.Fatal("parent reference not bound")
			}
			raw, _ := json.Marshal(r)
			value, err := strictJSON(raw)
			if err != nil || schemas.Validate("batch-monotonic-execution", value) != nil {
				t.Fatal("invalid SDK parent schema", err)
			}
		})
	}
}

func TestBatchSDKPreflightAndLateGuard(t *testing.T) {
	for _, late := range []bool{false, true} {
		t.Run(map[bool]string{false: "before-artifacts", true: "after-joined-runs"}[late], func(t *testing.T) {
			binary, _ := referenceFixture(t)
			ref, err := LoadMonotonicExecutableReference(binary)
			if err != nil {
				t.Fatal(err)
			}
			mutate := func() {
				if err := os.WriteFile(binary, []byte("\x7fELFchanged"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			invoke := sdkBatchInvoke(t, ref, nil)
			if late {
				invoke = sdkBatchInvoke(t, ref, mutate)
			} else {
				mutate()
			}
			ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
			defer cancel()
			root := filepath.Join(t.TempDir(), "batch")
			r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), BatchRuntimeOptions{Directory: root, BatchID: "synthetic_sdk_guard", Purpose: "functional", MonotonicReference: &ref, Invoke: invoke})
			if !errors.Is(err, ErrMonotonicProducerReference) {
				t.Fatal("changed source accepted", r, err)
			}
			if !late {
				if _, err := os.Stat(root); !os.IsNotExist(err) {
					t.Fatal("preflight created artifacts")
				}
			} else {
				var stored BatchReceipt
				data, err := os.ReadFile(filepath.Join(root, "execution-receipt.json"))
				if err != nil || json.Unmarshal(data, &stored) != nil || stored.Status != "invalid" || stored.Status != r.Status {
					t.Fatal("late failure published completed", stored, err)
				}
			}
		})
	}
}

func TestBatchComposeSDKProjectionOwnsReference(t *testing.T) {
	a, o, ports := batchComposeFixture(t)
	binary, _ := referenceFixture(t)
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil {
		t.Fatal(err)
	}
	o.MonotonicReference = &ref
	r, err := composeBatchRunOptions(a, o, ports)
	if err != nil || r.Deployment.MonotonicReference == nil || *r.Deployment.MonotonicReference != ref {
		t.Fatal(r, err)
	}
	ref.SHA256 = "changed"
	if r.Deployment.MonotonicReference.SHA256 == "changed" {
		t.Fatal("borrowed reference")
	}
}

func TestBatchSDKCancellationPreservesSourceAndAbort(t *testing.T) {
	binary, _ := referenceFixture(t)
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	root := filepath.Join(t.TempDir(), "batch")
	r, err := RunPreparedBatch(ctx, runtimeBatchFixture(t), BatchRuntimeOptions{Directory: root,
		BatchID: "synthetic_sdk_cancel", Purpose: "functional", MonotonicReference: &ref,
		Invoke: sdkBatchInvoke(t, ref, cancel)})
	if !errors.Is(err, context.Canceled) || r.Status != "aborted" || r.BlocksObserved != 0 ||
		r.ClockSource != monotonicProducerSource || r.ArtifactSHA256["producer-reference.json"] == "" {
		t.Fatal("cancel lost source or became observed", r, err)
	}
}
