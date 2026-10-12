package experiment

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestComposeCollectMissingRawDoesNotCertifyArtifactIO(t *testing.T) {
	a, err := newRunArtifacts(filepath.Join(t.TempDir(), "owned"), 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	if err := collectComposeRaw(a, false); err != nil {
		t.Fatal("pre-start missing raw", err)
	}
	if err := collectComposeRaw(a, true); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("missing required raw accepted", err)
	}
	staging := filepath.Join(a.directory, "staging")
	if err := os.Mkdir(staging, 0700); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"policy-traces.jsonl", "health-events.jsonl"} {
		a.allowed[name] = true
		if err := os.WriteFile(filepath.Join(staging, name), []byte("raw\n"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := collectComposeRaw(a, true); err != nil {
		t.Fatal(err)
	}
	if _, err := a.closePayloads(); err != nil {
		t.Fatal(err)
	}
}

func TestComposeLogsRetainIOFailureAfterCancellation(t *testing.T) {
	a, err := newRunArtifacts(filepath.Join(t.TempDir(), "owned"), 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	f, err := a.file("k6.stdout")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	w := &composeCancelWriter{target: f, cancel: cancel}
	if _, err := w.Write(make([]byte, 64<<10)); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal(err)
	}
	// A CLI can return cancellation instead of the copy error. Its owner must
	// retain the writer's typed error independently of that process result.
	if ctx.Err() == nil || !errors.Is(w.err, ErrRunArtifacts) {
		t.Fatal("lost writer error")
	}
	if _, err := a.closePayloads(); err != nil {
		t.Fatal(err)
	}
}

func TestComposeCleanupGetsFreshBudgetAfterCollectorDeadline(t *testing.T) {
	called := false
	collectErr, cleanupErr := composeTeardown(time.Millisecond, func(ctx context.Context) error {
		<-ctx.Done()
		return ctx.Err()
	}, func(ctx context.Context) error {
		called = true
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if _, bounded := ctx.Deadline(); !bounded {
			t.Fatal("unbounded cleanup")
		}
		return nil
	})
	if !called || !errors.Is(collectErr, context.DeadlineExceeded) || cleanupErr != nil {
		t.Fatal(collectErr, cleanupErr)
	}
}
