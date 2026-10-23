package experiment

import (
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"
)

var ErrMonotonicProducerReference = errors.New("monotonic producer reference invalid or changed")

// MonotonicExecutableReference records identity/integrity, never attestation.
// Values are copied before async producer ownership begins.
type MonotonicExecutableReference struct {
	Kind             string `json:"kind"`
	ClockSource      string `json:"clock_source"`
	Path             string `json:"path"`
	Bytes            int64  `json:"bytes"`
	SHA256           string `json:"sha256"`
	DescriptorPath   string `json:"descriptor_path"`
	DescriptorSHA256 string `json:"descriptor_sha256"`
	ReportedVersion  string `json:"reported_version"`
	BaseK6Commit     string `json:"base_k6_commit"`
	GoVersion        string `json:"go_version"`
	SourceVerified   bool   `json:"source_verified"`
}

func referenceFile(path string, limit int64, elf, keep bool) (int64, string, []byte, error) {
	bad := ErrMonotonicProducerReference
	before, err := os.Lstat(path)
	if err != nil || !before.Mode().IsRegular() || before.Size() > limit {
		return 0, "", nil, bad
	}
	f, err := os.Open(path)
	if err != nil {
		return 0, "", nil, bad
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil || !os.SameFile(before, opened) {
		return 0, "", nil, bad
	}
	r := bufio.NewReader(f)
	if elf {
		head, err := r.Peek(4)
		if err != nil || string(head) != "\x7fELF" {
			return 0, "", nil, bad
		}
	}
	h := sha256.New()
	reader := io.TeeReader(io.LimitReader(r, limit+1), h)
	var raw []byte
	var size int64
	if keep {
		raw, err = io.ReadAll(reader)
		size = int64(len(raw))
	} else {
		size, err = io.Copy(io.Discard, reader)
	}
	after, statErr := os.Lstat(path)
	if err != nil || statErr != nil || size != before.Size() || size > limit || !os.SameFile(before, after) || before.ModTime() != after.ModTime() || before.Size() != after.Size() {
		return 0, "", nil, bad
	}
	if f.Close() != nil {
		return 0, "", nil, bad
	}
	return size, hex.EncodeToString(h.Sum(nil)), raw, nil
}

func LoadMonotonicExecutableReference(binary string) (MonotonicExecutableReference, error) {
	bad := ErrMonotonicProducerReference
	path, err := filepath.Abs(binary)
	if err != nil {
		return MonotonicExecutableReference{}, bad
	}
	descriptor := filepath.Join(filepath.Dir(path), "report.json")
	_, descriptorSHA, raw, err := referenceFile(descriptor, 65536, false, true)
	if err != nil {
		return MonotonicExecutableReference{}, bad
	}
	v, err := strictJSON(raw)
	m, ok := v.(map[string]any)
	if !utf8.Valid(raw) || err != nil || !ok || m["kind"] != "k6_monotonic_module_feasibility" || m["schema_version"] != json.Number("1") || m["status"] != "feasibility_observed" || m["cleanup_verified"] != true || m["stock_release_archive"] != false || m["source_verified"] != false || m["base_k6_commit"] != "e0887846143ab176d4b5483c9d52cf3b3e009f1a" || m["go_version"] != "go version go1.27.2 linux/amd64" {
		return MonotonicExecutableReference{}, bad
	}
	for _, name := range []string{"native", "docker"} {
		fixture, ok := m[name].(map[string]any)
		if !ok || fixture["vus"] != json.Number("4") || fixture["readings"] != json.Number("4000") || fixture["common_epoch_verified"] != true || fixture["scenario_start_has_monotonic"] != true {
			return MonotonicExecutableReference{}, bad
		}
	}
	version, ok := m["reported_version"].(string)
	if !ok || len(version) > 4096 || !strings.Contains(version, "k6/x/arrclock_spike [js]") {
		return MonotonicExecutableReference{}, bad
	}
	size, digest, _, err := referenceFile(path, 128<<20, true, false)
	if err != nil || m["custom_binary_sha256"] != digest {
		return MonotonicExecutableReference{}, bad
	}
	return MonotonicExecutableReference{Kind: "custom_monotonic_k6_reference", ClockSource: monotonicProducerSource, Path: path, Bytes: size, SHA256: digest, DescriptorPath: descriptor, DescriptorSHA256: descriptorSHA, ReportedVersion: version, BaseK6Commit: m["base_k6_commit"].(string), GoVersion: m["go_version"].(string)}, nil
}

func (r MonotonicExecutableReference) Check() error {
	current, err := LoadMonotonicExecutableReference(r.Path)
	if err != nil || current != r {
		return ErrMonotonicProducerReference
	}
	return nil
}
