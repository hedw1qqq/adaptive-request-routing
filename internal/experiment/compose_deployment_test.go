package experiment

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func deploymentFixture(t *testing.T) (Config, ComposeDeploymentOptions) {
	t.Helper()
	c := serviceFixture(t)
	o := ComposeDeploymentOptions{Project: "arr-run-0123456789ab", Directory: filepath.Join(t.TempDir(), "new-run"), SourceRoot: t.TempDir(), AppImage: "sha256:" + strings.Repeat("1", 64),
		Images:            ComposeImages{Generator: "grafana/k6@sha256:" + strings.Repeat("2", 64), Prometheus: "prom/prometheus@sha256:" + strings.Repeat("3", 64), Grafana: "grafana/grafana@sha256:" + strings.Repeat("4", 64)},
		ReplicaAdminPorts: []uint16{12001, 12002, 12003, 12004}, RouterPort: 12005, RouterAdminPort: 12006, ClockPort: 12007, PrometheusPort: 12008, GrafanaPort: 12009,
		AuxiliaryResources: ResourceConfig{CPUs: "0", MemoryMB: 512, GOMAXPROCS: 1}, AppUID: 2468, AppGID: 2469, Lifetime: time.Minute}
	return c, o
}

func TestComposeDeploymentExactConfigTopology(t *testing.T) {
	c, o := deploymentFixture(t)
	d, err := BuildComposeDeployment(c, "deployment_run", o)
	if err != nil {
		t.Fatal(err)
	}
	var spec map[string]any
	if err := json.Unmarshal(d.JSON, &spec); err != nil {
		t.Fatal(err)
	}
	services := spec["services"].(map[string]any)
	if len(services) != c.Replicas.Count+5 {
		t.Fatal("service count", len(services))
	}
	r := services["router"].(map[string]any)
	if r["user"] != "2468:2469" {
		t.Fatal("deployment UID lost", r["user"])
	}
	volumes := r["volumes"].([]any)
	if volumes[0].(map[string]any)["source"] != filepath.ToSlash(filepath.Join(o.Directory, "input")) {
		t.Fatal("config exposes private0700 root instead of readable input mount")
	}
	commands := r["command"].([]any)
	if !containsCommand(commands, "--config=/data/resolved-config.json") || containsCommand(commands, "--policy=p2c_dae") || !containsCommand(commands, "--run-id=deployment_run") {
		t.Fatal(commands)
	}
	if r["cpuset"] != c.Resources.Router.CPUs || r["mem_limit"] != float64(c.Resources.Router.MemoryMB*1024*1024) || r["image"] != o.AppImage {
		t.Fatal(r)
	}
	for i, e := range c.Replicas.Endpoints {
		p := services[e.ID].(map[string]any)
		if p["entrypoint"].([]any)[0] != "/replica" || p["cpuset"] != c.Resources.Replica.CPUs || !containsCommand(p["command"].([]any), "--id="+e.ID) || d.Targets[i].ID != e.ID {
			t.Fatal(p)
		}
	}
	g := services["generator"].(map[string]any)
	if g["image"] != o.Images.Generator || len(g["networks"].([]any)) != 2 || g["ports"] != nil {
		t.Fatal(g)
	}
	env := g["environment"].(map[string]any)
	if env["ARR_CLOCK_TOKEN"] != "${ARR_CLOCK_TOKEN:?required}" || env["ARR_CLOCK_ENDPOINT"] != "http://clock-relay:9082/clock/v1/probe" {
		t.Fatal(env)
	}
	h := services["clock-relay"].(map[string]any)
	if len(h["networks"].([]any)) != 2 || h["ports"].([]any)[0] != "127.0.0.1:12007:9083" {
		t.Fatal(h)
	}
	nets := spec["networks"].(map[string]any)
	if len(nets) != 3 || nets["clock"].(map[string]any)["internal"] != true {
		t.Fatal(nets)
	}
	if d.ConfigSHA256 == "" || d.RouterOrigin != "http://127.0.0.1:12005" || d.ClockOrigin != "http://127.0.0.1:12007" || len(d.Targets) != 4 {
		t.Fatal(d)
	}
	if strings.Contains(string(d.JSON), "tau_fast") || strings.Contains(string(d.JSON), "18446744073709551615") {
		t.Fatal("science settings duplicated in Compose")
	}
	if !strings.Contains(string(d.PrometheusJSON), "replica-4:9081") || !strings.Contains(string(d.PrometheusJSON), "router:9080") {
		t.Fatal(string(d.PrometheusJSON))
	}
}

func containsCommand(rows []any, want string) bool {
	for _, row := range rows {
		if row == want {
			return true
		}
	}
	return false
}

func TestComposeDeploymentRejectsUnsafeBeforeIO(t *testing.T) {
	for _, change := range []func(*Config, *ComposeDeploymentOptions){
		func(c *Config, o *ComposeDeploymentOptions) { o.Project = "main" },
		func(c *Config, o *ComposeDeploymentOptions) { o.AppImage = "latest" },
		func(c *Config, o *ComposeDeploymentOptions) { o.Images.Generator = "grafana/k6:latest" },
		func(c *Config, o *ComposeDeploymentOptions) { o.ClockPort = o.RouterPort },
		func(c *Config, o *ComposeDeploymentOptions) { o.ClockPort = 0 },
		func(c *Config, o *ComposeDeploymentOptions) { o.AppUID = 0 },
		func(c *Config, o *ComposeDeploymentOptions) { o.AppGID = -1 },
		func(c *Config, o *ComposeDeploymentOptions) { o.ReplicaAdminPorts = o.ReplicaAdminPorts[:1] },
		func(c *Config, o *ComposeDeploymentOptions) { o.Directory = "relative" },
		func(c *Config, o *ComposeDeploymentOptions) { o.Directory += "$HOME" },
		func(c *Config, o *ComposeDeploymentOptions) { o.Lifetime = 16 * time.Minute },
		func(c *Config, o *ComposeDeploymentOptions) { c.Observations.ScrapeIntervalMS = .001 },
		func(c *Config, o *ComposeDeploymentOptions) { c.Resources.Router.CPUs = "2-1" },
		func(c *Config, o *ComposeDeploymentOptions) { c.Replicas.Endpoints[0].URL = "http://external:8080" },
		func(c *Config, o *ComposeDeploymentOptions) {
			c.Replicas.Endpoints[0].ID = "router"
			c.InitialStates[0].ReplicaID = "router"
			c.Replicas.Endpoints[0].URL = "http://router:8080"
		},
	} {
		c, o := deploymentFixture(t)
		change(&c, &o)
		if _, err := BuildComposeDeployment(c, "safe", o); err == nil {
			t.Fatal("invalid deployment accepted", o)
		}
	}
}

func TestComposeCPUSetBounds(t *testing.T) {
	for _, valid := range []string{"0", "0-2,4", "4095", "0-4095"} {
		if !validCPUSet(valid) {
			t.Fatal("valid CPU set rejected", valid)
		}
	}
	for _, invalid := range []string{"", "-1", "0,0", "0-2,1", "4096", "2-1", "0-999999999999999999", "0,,1", "0-", "1 2", "+1"} {
		if validCPUSet(invalid) {
			t.Fatal("unsafe CPU set accepted", invalid)
		}
	}
}

func TestComposeDeploymentCLI(t *testing.T) {
	root := os.Getenv("ARR_COMPOSE_SPEC_FIXTURE_DIR")
	if root == "" {
		t.Skip("ARR_COMPOSE_SPEC_FIXTURE_DIR not set")
	}
	if err := os.Mkdir(root, 0700); err != nil {
		t.Fatal(err)
	}
	c, o := deploymentFixture(t)
	o.Directory = root
	var err error
	o.SourceRoot, err = filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	d, err := BuildComposeDeployment(c, "compose_spec_fixture", o)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(root, "compose.json")
	if err := os.WriteFile(path, d.JSON, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "prometheus.json"), d.PrometheusJSON, 0600); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "docker", "compose", "-p", o.Project, "-f", path, "config", "--format", "json")
	for _, entry := range os.Environ() {
		if !strings.HasPrefix(entry, "ARR_CLOCK_TOKEN=") {
			cmd.Env = append(cmd.Env, entry)
		}
	}
	cmd.Env = append(cmd.Env, "ARR_CLOCK_TOKEN="+strings.Repeat("0", 64)) // config validation only, never used by a server.
	raw, err := cmd.Output()
	if err != nil {
		t.Fatal("actual Compose rejects generated spec", err)
	}
	if len(raw) > 256<<10 {
		t.Fatal("oversized Compose config")
	}
	var spec map[string]any
	if err := json.Unmarshal(raw, &spec); err != nil {
		t.Fatal(err)
	}
	if len(spec["services"].(map[string]any)) != 9 {
		t.Fatal("normalized Compose service mismatch")
	}
	// Resolved config contains a dummy token; do not save/print any Env dump.
	t.Log("actual Compose accepted exact9services/3networks spec; no containers created")
}
