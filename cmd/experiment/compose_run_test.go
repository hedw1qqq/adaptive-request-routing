package main

import (
	"bytes"
	"encoding/json"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func TestComposeRunCLIRejectsInvalidOptionsBeforeArtifacts(t *testing.T) {
	c, err := experiment.LoadConfig("../../tests/fixtures/contracts/config-valid.json")
	if err != nil {
		t.Fatal(err)
	}
	r, err := experiment.ResolveLoad(c, experiment.ResolveOptions{RunID: "synthetic_cli", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	resolution := filepath.Join(t.TempDir(), "resolution.json")
	raw, _ := json.Marshal(r)
	if err := os.WriteFile(resolution, raw, 0600); err != nil {
		t.Fatal(err)
	}
	sourceRoot, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	for _, extra := range [][]string{{}, {"--purpose", "confirmatory"}, {"--timeout", "0s"}, {"--timeout", "16m"}, {"--cleanup-timeout", "0s"}, {"--artifact-budget-bytes", "1"}, {"--monotonic-k6", "missing-sdk"}, {"extra"}} {
		out := filepath.Join(t.TempDir(), "new-run")
		args := []string{"run-compose", "--resolution", resolution, "--source-root", sourceRoot, "--output", out, "--context", "default", "--app-image", "sha256:" + strings.Repeat("1", 64), "--aux-cpus", "0"}
		if len(extra) != 0 {
			args = append(args, "--purpose", "functional")
		}
		if err := run(append(args, extra...), &bytes.Buffer{}); err == nil {
			t.Fatal("invalid options accepted", extra)
		}
		if _, err := os.Stat(out); !os.IsNotExist(err) {
			t.Fatal("preflight created artifacts", err)
		}
	}
}

func TestComposeCLILockedImagesAreStrict(t *testing.T) {
	raw, err := os.ReadFile("../../infra/images.lock.json")
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "images.json")
	for _, malformed := range []string{
		strings.Replace(string(raw), `"schema_version": 1`, `"schema_version": 1,"schema_version": 1`, 1),
		strings.Replace(string(raw), `"schema_version"`, `"SCHEMA_VERSION"`, 1),
		strings.Replace(string(raw), "linux/amd64", "linux/arm64", 1),
		strings.Replace(string(raw), `"reference"`, `"REFERENCE"`, 1),
	} {
		if err := os.WriteFile(path, []byte(malformed), 0600); err != nil {
			t.Fatal(err)
		}
		if _, err := loadComposeImages(path); err == nil {
			t.Fatal("invalid lock accepted")
		}
	}
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	images, err := loadComposeImages(path)
	if err != nil || !strings.HasPrefix(images.Generator, "grafana/k6@sha256:") {
		t.Fatal(images, err)
	}
}

func TestComposeCLIPortsAreDistinctAndHeld(t *testing.T) {
	ports, release, err := reserveComposePorts(9)
	if err != nil {
		t.Fatal(err)
	}
	defer release()
	seen := map[uint16]bool{}
	for _, port := range ports {
		if port == 0 || seen[port] {
			t.Fatal("duplicate port", port)
		}
		seen[port] = true
		l, err := net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(int(port)))
		if err == nil {
			_ = l.Close()
			t.Fatal("port was not reserved", port)
		}
	}
}
