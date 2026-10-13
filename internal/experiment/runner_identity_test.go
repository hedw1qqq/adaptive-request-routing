package experiment

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestRunnerExecutableObservationBounded(t *testing.T) {
	path := filepath.Join(t.TempDir(), "synthetic-executable")
	if err := os.WriteFile(path, []byte("synthetic"), 0600); err != nil {
		t.Fatal(err)
	}
	x, err := observeRunnerExecutable(path, "synthetic_runner", 32)
	if err != nil || x.Bytes != 9 || len(x.SHA256) != 64 || x.RunID != "synthetic_runner" {
		t.Fatal(x, err)
	}
	if _, err := observeRunnerExecutable(path, "synthetic_runner", 8); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("oversized runner accepted", err)
	}
	if err := os.WriteFile(path, nil, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := observeRunnerExecutable(path, "synthetic_runner", 32); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("empty runner accepted", err)
	}
}

func TestRunnerExecutableOwnObservation(t *testing.T) {
	path, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	x, err := observeRunnerExecutable(path, "synthetic_runner", runnerExecutableLimit)
	if err != nil || x.GoVersion == "" || x.GOOS == "" || x.GOARCH == "" || x.ResearchResults {
		t.Fatal(x, err)
	}
}

func TestRunnerExecutableSymlinkAndMutation(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "synthetic-executable")
	if err := os.WriteFile(path, []byte("before"), 0600); err != nil {
		t.Fatal(err)
	}
	before, err := observeRunnerExecutable(path, "synthetic_runner", 32)
	if err != nil {
		t.Fatal(err)
	}
	before.Phase, before.Status = "before", "captured"
	a, err := newRunArtifacts(filepath.Join(root, "run"), 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	a.allowed["runner-executable-after.json"] = true
	t.Cleanup(func() { _, _ = a.closePayloads() })
	if err := os.WriteFile(path, []byte("changed"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := verifyComposeRunner(a, path, before); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("runner mutation accepted", err)
	}
	link := filepath.Join(root, "link")
	if err := os.Symlink(path, link); err != nil {
		t.Skip("host symlink unavailable")
	}
	if _, err := observeRunnerExecutable(link, "synthetic_runner", 32); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("symlink accepted", err)
	}
}
