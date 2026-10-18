package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestPreparedInputsSnapshotExactAndImmutable(t *testing.T) {
	c := commonTemplate(t)
	c.Arrivals.ReferenceCapacityRPS = 1000.5
	b, err := NewPreparedBatch(canonicalOptions(), map[string]Config{"delay": c}, []BatchSelection{{CellKey: "delay/E01", Block: 2006}}, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	raw := b.batchInputsJSON()
	var captured preparedBatchInputs
	if err := json.Unmarshal(raw, &captured); err != nil {
		t.Fatal(err)
	}
	if captured.Kind != "protocol2_prepared_inputs" || captured.Registration != nil || captured.ResearchResults {
		t.Fatal(captured.Kind)
	}
	if digest([]byte(captured.Templates["delay"])) != b.Schedule().TemplateSHA256["delay"] {
		t.Fatal("template bytes/hash lost")
	}
	var template Config
	if err := json.Unmarshal([]byte(captured.Templates["delay"]), &template); err != nil || template.Arrivals.ReferenceCapacityRPS != 1000.5 {
		t.Fatal(template.Arrivals, err)
	}
	var plan Plan
	if err := json.Unmarshal([]byte(captured.PlanJSON), &plan); err != nil || plan.WorkloadRuns != 468 {
		t.Fatal(plan.WorkloadRuns, err)
	}
	file := append(append([]byte(nil), raw...), '\n')
	if b.Schedule().InputsSHA256 != digest(file) || b.Schedule().InputsBytes != int64(len(file)) {
		t.Fatal("input file descriptor mismatch")
	}
	if b.Schedule().MetadataReserveBytes < 2*int64(len(file))+65536+int64(b.Schedule().WorstRunAttempts)*73728 {
		t.Fatal("capture not reserved")
	}
	raw[0] = '!'
	c.Arrivals.ReferenceCapacityRPS = 1
	if b.batchInputsJSON()[0] != '{' {
		t.Fatal("caller mutated snapshot")
	}
}

func TestPreparedInputsRetainRegistrationBytesAfterSourceMutation(t *testing.T) {
	path, _ := writeRegistrationFixture(t, true)
	registrationRaw, _ := os.ReadFile(path)
	selectionPath := filepath.Join(filepath.Dir(path), "selection.json")
	selectionRaw, _ := os.ReadFile(selectionPath)
	v, err := LoadRegistration(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("changed"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(selectionPath, []byte("changed"), 0600); err != nil {
		t.Fatal(err)
	}
	b, err := NewPreparedBatch(v.Options(), map[string]Config{"delay": commonTemplate(t)}, []BatchSelection{{CellKey: "delay/E01", Block: 2006}}, batchLimitsFixture())
	if err != nil {
		t.Fatal(err)
	}
	var captured preparedBatchInputs
	if err := json.Unmarshal(b.batchInputsJSON(), &captured); err != nil {
		t.Fatal(err)
	}
	if captured.Registration == nil || captured.Registration.RegistrationJSON != string(registrationRaw) ||
		captured.Registration.PilotSelectionJSON == nil || *captured.Registration.PilotSelectionJSON != string(selectionRaw) {
		t.Fatal("registration reconstructed or reread")
	}
}

func TestBatchPersistsInputsBeforeDispatchAndRejectsCorruptSnapshot(t *testing.T) {
	b := runtimeBatchFixture(t)
	root := filepath.Join(t.TempDir(), "batch")
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	invoke := syntheticBatchInvoke(t, func(BatchAssignment) {
		raw, err := os.ReadFile(filepath.Join(root, "batch-inputs.json"))
		if err != nil || digest(raw) != b.Schedule().InputsSHA256 {
			t.Fatal("dispatch before input capture", err)
		}
	})
	r, err := RunPreparedBatch(ctx, b, BatchRuntimeOptions{Directory: root, BatchID: "synthetic_inputs", Purpose: "functional", Invoke: invoke})
	if err != nil || r.ArtifactSHA256["batch-inputs.json"] != b.Schedule().InputsSHA256 {
		t.Fatal(r, err)
	}
	b.inputs[0] = '!'
	badRoot := filepath.Join(t.TempDir(), "bad")
	_, err = RunPreparedBatch(ctx, b, BatchRuntimeOptions{Directory: badRoot, BatchID: "synthetic_inputs", Purpose: "functional", Invoke: invoke})
	if !errors.Is(err, ErrBatchExecution) {
		t.Fatal("corrupt prepared inputs accepted", err)
	}
	if _, err := os.Stat(badRoot); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("corrupt snapshot created artifacts", err)
	}
}
