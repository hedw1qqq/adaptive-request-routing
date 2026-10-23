package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func referenceFixture(t *testing.T) (string, map[string]any) {
	t.Helper()
	dir := t.TempDir()
	binary := filepath.Join(dir, "custom-k6")
	raw := []byte("\x7fELFsynthetic fixture, not executable")
	if err := os.WriteFile(binary, raw, 0600); err != nil {
		t.Fatal(err)
	}
	h := sha256.Sum256(raw)
	m := map[string]any{"kind": "k6_monotonic_module_feasibility", "schema_version": 1, "status": "feasibility_observed", "cleanup_verified": true, "base_k6_commit": "e0887846143ab176d4b5483c9d52cf3b3e009f1a", "stock_release_archive": false, "go_version": "go version go1.27.2 linux/amd64", "custom_binary_sha256": hex.EncodeToString(h[:]), "reported_version": "custom k6\n k6/x/arrclock_spike [js]\n", "source_verified": false}
	for _, k := range []string{"native", "docker"} {
		m[k] = map[string]any{"vus": 4, "readings": 4000, "common_epoch_verified": true, "scenario_start_has_monotonic": true}
	}
	writeReferenceDescriptor(t, binary, m)
	return binary, m
}
func writeReferenceDescriptor(t *testing.T, binary string, m map[string]any) {
	t.Helper()
	raw, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(filepath.Dir(binary), "report.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
}
func TestMonotonicExecutableReference(t *testing.T) {
	binary, m := referenceFixture(t)
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil || ref.SourceVerified || ref.ClockSource != monotonicProducerSource {
		t.Fatal(ref, err)
	}
	if err = ref.Check(); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(binary, []byte("\x7fELFchanged"), 0600); err != nil {
		t.Fatal(err)
	}
	if ref.Check() == nil {
		t.Fatal("late binary mutation accepted")
	}
	m["custom_binary_sha256"] = "bad"
	writeReferenceDescriptor(t, binary, m)
	if _, err = LoadMonotonicExecutableReference(binary); err == nil {
		t.Fatal("unmatched descriptor")
	}
}
func TestMonotonicExecutableDescriptorRejections(t *testing.T) {
	for _, name := range []string{"version", "go", "source", "cleanup", "base", "native", "stock", "missing"} {
		t.Run(name, func(t *testing.T) {
			binary, m := referenceFixture(t)
			switch name {
			case "version":
				m["reported_version"] = "k6 v2.3.0"
			case "go":
				m["go_version"] = "go version go1.26.8 linux/amd64"
			case "source":
				m["source_verified"] = true
			case "cleanup":
				m["cleanup_verified"] = false
			case "base":
				m["base_k6_commit"] = "other"
			case "native":
				delete(m, "native")
			case "stock":
				m["stock_release_archive"] = true
			case "missing":
				delete(m, "stock_release_archive")
			}
			writeReferenceDescriptor(t, binary, m)
			if _, err := LoadMonotonicExecutableReference(binary); err == nil {
				t.Fatal("unsupported producer accepted")
			}
		})
	}
}

func TestMonotonicExecutableDescriptorInvalidUTF8(t *testing.T) {
	binary, m := referenceFixture(t)
	raw, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	raw = append(raw[:len(raw)-1], []byte(",\"note\":\"\xff\"}")...)
	if err := os.WriteFile(filepath.Join(filepath.Dir(binary), "report.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadMonotonicExecutableReference(binary); err == nil {
		t.Fatal("invalid UTF8 descriptor accepted")
	}
}
