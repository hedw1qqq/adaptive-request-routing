package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestRunArtifactsExclusiveBudgetAndPayloadHashes(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "run")
	a, err := newRunArtifacts(dir, 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	if err := a.writeJSON("resolution.json", map[string]string{"run_id": "r"}, true); err != nil {
		t.Fatal(err)
	}
	if _, err := newRunArtifacts(dir, 64<<10); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("existing run overwritten", err)
	}
	if _, err := a.file("../outside"); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("unsafe filename accepted", err)
	}
	f, err := a.file("k6.stdout")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write(make([]byte, 64<<10)); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("budget bypass", err)
	}
	hashes, err := a.closePayloads()
	if err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(filepath.Join(dir, "resolution.json"))
	if err != nil {
		t.Fatal(err)
	}
	h := sha256.Sum256(raw)
	if hashes["resolution.json"] != hex.EncodeToString(h[:]) {
		t.Fatal("hash does not cover stored bytes", hashes)
	}
	if _, err := f.Write([]byte("late")); err == nil {
		t.Fatal("writer survived close")
	}
	if err := a.receipt(map[string]string{"status": "invalid"}); err != nil {
		t.Fatal("no room for failure receipt", err)
	}
	if err := a.receipt(map[string]string{"status": "completed"}); err == nil {
		t.Fatal("receipt replaced")
	}
}

func TestRunArtifactsFileFailureRetainedAndReceiptFailureNotPublished(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "run")
	a, err := newRunArtifacts(dir, 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	f, err := a.file("k6.stdout")
	if err != nil {
		t.Fatal(err)
	}
	if err := f.file.Close(); err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("lost")); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("closed storage accepted write", err)
	}
	if _, err := a.closePayloads(); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("failed Sync/Close not reported", err)
	}
	if err := a.receipt(make(chan int)); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("unsupported receipt published", err)
	}
	if _, err := os.Stat(filepath.Join(dir, "execution-receipt.json")); !os.IsNotExist(err) {
		t.Fatal("failed receipt exposed final file", err)
	}
}
