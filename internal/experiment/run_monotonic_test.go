package experiment

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestNativeMonotonicRunReferencePrecedesArtifacts(t *testing.T) {
	r, targets, _ := nativeRunFixture(t, 1, false)
	binary, _ := referenceFixture(t)
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil {
		t.Fatal(err)
	}
	ref.SHA256 = "bad"
	dir := filepath.Join(t.TempDir(), "must-not-exist")
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	receipt, err := RunNative(ctx, r, NativeRunOptions{Directory: dir, Binary: binary, Script: filepath.Join("..", "..", "load", "monotonic-bound-workload.mjs"), Targets: targets, ArtifactBudgetBytes: 64 << 20, AdminTimeout: time.Second, MonotonicReference: &ref})
	if err == nil || receipt.Kind != "" {
		t.Fatal("bad reference accepted", receipt, err)
	}
	if _, err := os.Lstat(dir); !os.IsNotExist(err) {
		t.Fatal("bad reference created artifacts", err)
	}
}

func TestMonotonicDeploymentAndImportClosure(t *testing.T) {
	c, o := deploymentFixture(t)
	binary, _ := referenceFixture(t)
	ref, err := LoadMonotonicExecutableReference(binary)
	if err != nil {
		t.Fatal(err)
	}
	o.MonotonicReference = &ref
	d, err := BuildComposeDeployment(c, streamRun, o)
	if err != nil {
		t.Fatal(err)
	}
	var spec struct {
		Services map[string]struct {
			Entrypoint  []string
			Command     []string
			Environment map[string]string
			Volumes     []composeBind
		}
	}
	if err := json.Unmarshal(d.JSON, &spec); err != nil {
		t.Fatal(err)
	}
	g, h := spec.Services["generator"], spec.Services["clock-relay"]
	if len(g.Entrypoint) != 1 || g.Entrypoint[0] != "/arr-k6" || g.Command[len(g.Command)-1] != "/work/load/monotonic-bound-workload.mjs" || g.Environment["ARR_MONOTONIC_BOUND"] != "1" || g.Environment["ARR_CLOCK_ENDPOINT"] != "http://clock-relay:9082/clock/v1/monotonic-probe" || h.Command[len(h.Command)-1] != "--clock-source="+monotonicProducerSource {
		t.Fatal(g, h)
	}
	found := false
	for _, m := range g.Volumes {
		if m.Target == "/arr-k6" {
			found = true
			if m.Source != filepath.ToSlash(ref.Path) || !m.ReadOnly {
				t.Fatal(m)
			}
		}
	}
	if !found {
		t.Fatal("missing readonly executable")
	}
	a, err := newRunArtifacts(filepath.Join(t.TempDir(), "run"), 4<<20)
	if err != nil {
		t.Fatal(err)
	}
	defer a.closePayloads()
	if err := os.Mkdir(filepath.Join(a.directory, "input"), 0755); err != nil {
		t.Fatal(err)
	}
	root, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	inputs, err := prepareComposeGenerator(a, root, true)
	if err != nil {
		t.Fatal(err)
	}
	if len(inputs.Files) != 5 {
		t.Fatal("incomplete import closure", inputs.Files)
	}
	if err := verifyComposeGenerator(a, inputs); err != nil {
		t.Fatal(err)
	}
}
