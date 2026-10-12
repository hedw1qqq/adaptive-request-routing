package experiment

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestComposePrometheusConfigReadableCopy(t *testing.T) {
	verifyComposeReadableCopy(t)
}

func verifyComposeReadableCopy(t *testing.T) {
	t.Helper()
	c, o := deploymentFixture(t)
	r, err := ResolveLoad(c, ResolveOptions{RunID: "readable_config", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	d, err := BuildComposeDeployment(c, r.LoadPlan.RunID, o)
	if err != nil {
		t.Fatal(err)
	}
	a, err := newRunArtifacts(o.Directory, 64<<10)
	if err != nil {
		t.Fatal(err)
	}
	a.allowed["prometheus.json"] = true
	t.Cleanup(func() {
		if !a.closed {
			_, _ = a.closePayloads()
		}
	})
	if err := a.writeJSON("prometheus.json", json.RawMessage(d.PrometheusJSON), true); err != nil {
		t.Fatal(err)
	}
	if err := prepareComposeInput(a, r, d.PrometheusJSON); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(o.Directory, "input", "prometheus.json")
	data, err := os.ReadFile(path)
	if err != nil || !bytes.Equal(data, d.PrometheusJSON) {
		t.Fatal("missing public-readable config copy", err)
	}
	if runtime.GOOS != "windows" {
		stat, _ := os.Stat(path)
		if stat.Mode().Perm() != 0644 {
			t.Fatal("Prometheus UID cannot read copy", stat.Mode())
		}
		private, _ := os.Stat(filepath.Join(o.Directory, "prometheus.json"))
		if private.Mode().Perm() != 0600 {
			t.Fatal("private payload permissions widened")
		}
	}
	var spec struct {
		Services map[string]struct{ Volumes []struct{ Source string } }
	}
	if json.Unmarshal(d.JSON, &spec) != nil || spec.Services["prometheus"].Volumes[0].Source != filepath.ToSlash(path) {
		t.Fatal("Prometheus mounts private payload instead of readable copy")
	}
	if _, err := a.closePayloads(); err != nil {
		t.Fatal(err)
	}
}
