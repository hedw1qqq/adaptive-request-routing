package experiment

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestComposeReceiptReserveCoversMaximumMemberHashMap(t *testing.T) {
	directory := filepath.Join(t.TempDir(), "owned")
	a, err := newComposeRunArtifacts(directory, 1<<20, 128)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if !a.closed {
			_, _ = a.closePayloads()
		}
	})
	f, err := a.file("resolution.json")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write(make([]byte, a.limit-a.reserve)); err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("overflow")); err == nil {
		t.Fatal("receipt reserve consumed by payload")
	}
	if _, err := a.closePayloads(); err != nil {
		t.Fatal(err)
	}
	// Synthetic serialization fixture: hashes are deliberately not run data.
	hashes := map[string]string{}
	for i := range 128 {
		id := strings.Repeat("r", 61) + fmt.Sprintf("%03d", i)
		for _, suffix := range []string{".stdout", ".stderr"} {
			hashes[id+suffix] = strings.Repeat("a", 64)
		}
	}
	for name := range runFiles {
		hashes[name] = strings.Repeat("b", 64)
	}
	proof := ComposeExecutionReceipt{ExecutionReceipt: ExecutionReceipt{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_compose_functional_execution", RunID: strings.Repeat("r", 64), Status: "invalid", ArtifactSHA256: hashes}}
	raw, _ := json.Marshal(proof)
	if len(raw) <= receiptReserve {
		t.Fatal("fixture does not exceed old reserve")
	}
	if err := a.receipt(proof); err != nil {
		t.Fatal("large receipt rejected", len(raw), err)
	}
	if a.used+int64(len(raw)+1) > a.limit {
		t.Fatal("overall budget exceeded")
	}
}

func TestComposeReceiptBudgetRejectedBeforeDirectory(t *testing.T) {
	for _, members := range []int{0, 129, 128} {
		directory := filepath.Join(t.TempDir(), "invalid")
		if _, err := newComposeRunArtifacts(directory, 64<<10, members); err == nil {
			t.Fatal("invalid reserve/budget accepted", members)
		}
		if _, err := os.Stat(directory); !os.IsNotExist(err) {
			t.Fatal("invalid reserve mutated filesystem")
		}
	}
}
