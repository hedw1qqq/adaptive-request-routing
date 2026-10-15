package experiment

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestComposeOwnerLive(t *testing.T) {
	root, appImage := os.Getenv("ARR_COMPOSE_OWNER_FIXTURE_DIR"), os.Getenv("ARR_COMPOSE_APP_IMAGE")
	if root == "" {
		t.Skip("ARR_COMPOSE_OWNER_FIXTURE_DIR not set")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	t.Cleanup(cancel)
	if err := os.Mkdir(root, 0700); err != nil {
		t.Fatal(err)
	}
	for _, dir := range []string{"input", "staging"} {
		mode := os.FileMode(0755)
		if dir == "staging" {
			mode = 0777
		}
		if err := os.Mkdir(filepath.Join(root, dir), mode); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(filepath.Join(root, dir), mode); err != nil {
			t.Fatal(err)
		}
	}
	c, o := deploymentFixture(t)
	o.Directory = root
	o.AppImage = appImage
	var err error
	o.SourceRoot, err = filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	o.AppUID, o.AppGID = 65532, 65532
	if os.Getuid() > 0 && os.Getgid() > 0 {
		o.AppUID, o.AppGID = os.Getuid(), os.Getgid()
	}
	o.Lifetime = 2 * time.Minute
	c.Resources.Router.CPUs, c.Resources.Replica.CPUs, c.Resources.Generator.CPUs = "0", "0", "0" // functional shared CPU; not a calibrated profile.
	var tokenBytes [32]byte
	if _, err := rand.Read(tokenBytes[:]); err != nil {
		t.Fatal(err)
	}
	token := hex.EncodeToString(tokenBytes[:])
	var nonce [6]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		t.Fatal(err)
	}
	suffix := hex.EncodeToString(nonce[:])
	o.Project = "arr-run-" + suffix
	run := "owned_create_" + suffix
	raw, err := os.ReadFile(filepath.Join(o.SourceRoot, "infra", "images.lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var lock struct {
		Images map[string]struct{ Reference string }
	}
	if json.Unmarshal(raw, &lock) != nil {
		t.Fatal("invalid image lock")
	}
	o.Images = ComposeImages{Generator: lock.Images["k6"].Reference, Prometheus: lock.Images["prometheus"].Reference, Grafana: lock.Images["grafana"].Reference}
	var leases []net.Listener
	for i := 0; i < c.Replicas.Count+5; i++ {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		leases = append(leases, l)
		t.Cleanup(func() { _ = l.Close() })
		port := uint16(l.Addr().(*net.TCPAddr).Port)
		if i < c.Replicas.Count {
			o.ReplicaAdminPorts[i] = port
		} else {
			switch i - c.Replicas.Count {
			case 0:
				o.RouterPort = port
			case 1:
				o.RouterAdminPort = port
			case 2:
				o.ClockPort = port
			case 3:
				o.PrometheusPort = port
			case 4:
				o.GrafanaPort = port
			}
		}
	}
	d, err := BuildComposeDeployment(c, run, o)
	if err != nil {
		t.Fatal(err)
	}
	write := func(path string, b []byte) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(root, path), b, 0644); err != nil {
			t.Fatal(err)
		}
	}
	write("compose.json", d.JSON)
	write("prometheus.json", d.PrometheusJSON)
	write("input/prometheus.json", d.PrometheusJSON)
	config, _ := json.Marshal(c)
	write("input/resolved-config.json", append(config, '\n'))
	write("input/k6-config.json", []byte("{}\n"))
	contextOutput, err := exec.CommandContext(ctx, "docker", "context", "show").Output()
	if err != nil {
		t.Fatal(err)
	}
	var records []ComposeOwnership
	p, err := NewComposeOwner(ctx, c, ComposeOwnerOptions{Context: strings.TrimSpace(string(contextOutput)), RunID: run, Deployment: o, CommandTimeout: 5 * time.Second, Record: func(row ComposeOwnership) error { records = append(records, row); return nil }}, token)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		cleanup, stop := context.WithTimeout(context.Background(), 2*time.Minute)
		defer stop()
		if err := p.Cleanup(cleanup); err != nil {
			t.Error("owned cleanup unverified", err)
		}
		b, _ := json.Marshal(records)
		if err := os.WriteFile(filepath.Join(root, "ownership.json"), b, 0600); err != nil {
			t.Error(err)
		}
	})
	if err := p.Create(ctx); err != nil {
		t.Fatal("actual Compose create", err)
	}
	var settings []ComposeSettingsSnapshot
	for _, service := range []string{"router", "replica-1", "replica-2", "replica-3", "replica-4", "generator", "clock-relay", "prometheus", "grafana"} {
		s, err := p.VerifySettings(ctx, service)
		if err != nil {
			t.Fatal("actual settings", service, err)
		}
		settings = append(settings, s)
	}
	settingsJSON, _ := json.Marshal(settings)
	write("settings.json", settingsJSON)
	if err := p.Create(ctx); err == nil {
		t.Fatal("second create dispatch accepted")
	}
	if err := p.Start(ctx, "generator"); err == nil {
		t.Fatal("owner bypassed producer sole Start")
	}
	for _, lease := range leases {
		_ = lease.Close()
	}
	for _, e := range c.Replicas.Endpoints {
		if err := p.Start(ctx, e.ID); err != nil {
			t.Fatal(e.ID, err)
		}
	}
	for _, service := range []string{"router", "clock-relay", "prometheus", "grafana"} {
		if err := p.Start(ctx, service); err != nil {
			t.Fatal(service, err)
		}
	}
	readyCtx, readyCancel := context.WithTimeout(ctx, 15*time.Second)
	readyErr := waitComposeReadiness(readyCtx, d.Targets, d.RouterAdminOrigin, d.ClockOrigin, run, token)
	readyCancel()
	if readyErr != nil {
		t.Fatal("actual app/relay readiness", readyErr)
	}
	if id, err := p.ContainerID("generator"); err != nil || !dockerFullID.MatchString(id) {
		t.Fatal("missing fresh generator", id, err)
	}
	statsTargets := []engineStatsTarget{}
	for _, component := range []string{"generator", "clock-relay", "prometheus", "grafana"} {
		statsTargets = append(statsTargets, engineStatsTarget{Component: component, ContainerID: p.containers[component], ImageID: p.expected[component], Role: component})
	}
	stats, e := newEngineStatsClient(ctx, p.daemon, statsTargets)
	if e != nil {
		t.Fatal("owned stats bootstrap", e)
	}
	defer stats.Close()
	statsRows := []byte{}
	for batch := 0; batch < 2; batch++ {
		for _, target := range statsTargets {
			row, e := stats.Read(ctx, target.Component, p.generations[target.Component])
			if e != nil {
				failed, _ := json.Marshal(row)
				write("engine-stats-failed.json", failed)
				t.Fatal("owned stats read", target.Component, e)
			}
			if target.Component == "generator" {
				if row.Values != nil || row.Failure == nil {
					t.Fatal("fresh generator stats fabricated")
				}
			} else if row.Values == nil {
				t.Fatal("running auxiliary stats missing")
			}
			body, _ := json.Marshal(row)
			statsRows = append(statsRows, append(body, '\n')...)
		}
	}
	write("engine-stats.jsonl", statsRows)
	digest := sha256.Sum256(statsRows)
	statsProof, _ := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "owned_engine_stats_fixture", "run_id": run, "project": o.Project, "rows": 8, "sha256": hex.EncodeToString(digest[:]), "research_results": false, "runtime_verified": false, "resource_verified": false})
	write("engine-stats-proof.json", statsProof)
	proof, _ := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "owned_compose_creation_fixture", "project": o.Project, "run_id": run, "created_services": 9, "research_results": false, "resource_verified": false, "source_verified": false, "h1_eligible": false, "h2_eligible": false})
	write("fixture.json", proof)
	t.Log("actual Compose created9owned services/3networks;8started, generator intentionally fresh; cleanup verified separately")
}
