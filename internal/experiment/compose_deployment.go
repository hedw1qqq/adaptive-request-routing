package experiment

import (
	"encoding/json"
	"errors"
	"fmt"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

var ErrComposeDeployment = errors.New("compose: invalid deployment")
var composePinnedImage = regexp.MustCompile(`^[a-z0-9][a-z0-9./_-]{0,199}@sha256:[0-9a-f]{64}$`)

type ComposeImages struct{ Generator, Prometheus, Grafana string }
type ComposeDeploymentOptions struct {
	StudyCPause                                                         bool
	Project, Directory, SourceRoot, AppImage                            string
	Images                                                              ComposeImages
	ReplicaAdminPorts                                                   []uint16
	RouterPort, RouterAdminPort, ClockPort, PrometheusPort, GrafanaPort uint16
	AuxiliaryResources                                                  ResourceConfig
	AppUID, AppGID                                                      int
	Lifetime                                                            time.Duration
	MonotonicReference                                                  *MonotonicExecutableReference
}
type ComposeDeployment struct {
	JSON, PrometheusJSON                                       []byte
	Targets                                                    []AdminTarget
	RouterOrigin, RouterAdminOrigin, ClockOrigin, ConfigSHA256 string
}

// validCPUSet bounds parsing and rejects reversed/duplicate ranges. Host CPU
// availability is a separate inspection prerequisite, never guessed here.
func validCPUSet(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	seen := map[int]bool{}
	for _, part := range strings.Split(value, ",") {
		bounds := strings.Split(part, "-")
		if len(bounds) > 2 {
			return false
		}
		parse := func(s string) (int, bool) {
			if s == "" {
				return 0, false
			}
			for _, r := range s {
				if r < '0' || r > '9' {
					return 0, false
				}
			}
			n, err := strconv.Atoi(s)
			return n, err == nil && n <= 4095
		}
		lo, ok := parse(bounds[0])
		if !ok {
			return false
		}
		hi := lo
		if len(bounds) == 2 {
			hi, ok = parse(bounds[1])
			if !ok || hi < lo {
				return false
			}
		}
		for n := lo; n <= hi; n++ {
			if seen[n] {
				return false
			}
			seen[n] = true
		}
	}
	return true
}

// BuildComposeDeployment is pure. It neither checks the daemon nor creates
// paths/containers; the owner must persist and inspect this exact specification.
func BuildComposeDeployment(c Config, run string, o ComposeDeploymentOptions) (ComposeDeployment, error) {
	var d ComposeDeployment
	if o.StudyCPause {
		if c.Workload.Profile != "delay" || c.Replicas.Count != 4 || len(c.Events) != 0 {
			return d, ErrComposeDeployment
		}
		found := false
		for _, initial := range c.InitialStates {
			if initial.State != (FaultState{Available: true, ServiceMultiplier: 1}) {
				return d, ErrComposeDeployment
			}
			found = found || initial.ReplicaID == "replica-4"
		}
		if !found {
			return d, ErrComposeDeployment
		}
	}
	if !runReferenceShape(o.MonotonicReference) {
		return d, ErrComposeDeployment
	}
	s, err := c.RouterStartup(run)
	if err != nil {
		return d, errors.Join(ErrComposeDeployment, err)
	}
	if !dockerProjectName.MatchString(o.Project) || !strings.HasPrefix(o.Project, "arr-run-") || !dockerImageID.MatchString(o.AppImage) || strings.Contains(run, "$") || o.Lifetime <= 0 || o.Lifetime > 15*time.Minute || len(o.ReplicaAdminPorts) != c.Replicas.Count {
		return d, ErrComposeDeployment
	}
	if o.AppUID < 1 || o.AppUID > 65535 || o.AppGID < 1 || o.AppGID > 65535 {
		return d, ErrComposeDeployment
	}
	for _, path := range []string{o.Directory, o.SourceRoot} {
		if !filepath.IsAbs(path) || filepath.Clean(path) != path || strings.ContainsAny(path, "\x00\r\n$") {
			return d, ErrComposeDeployment
		}
	}
	for _, image := range []string{o.Images.Generator, o.Images.Prometheus, o.Images.Grafana} {
		if !composePinnedImage.MatchString(image) {
			return d, ErrComposeDeployment
		}
	}
	for _, r := range []ResourceConfig{c.Resources.Router, c.Resources.Replica, c.Resources.Generator, o.AuxiliaryResources} {
		if !validCPUSet(r.CPUs) || r.MemoryMB < 1 || r.MemoryMB > 1048576 || r.GOMAXPROCS < 1 || r.GOMAXPROCS > 4096 {
			return d, ErrComposeDeployment
		}
	}
	scrape, _ := duration(c.Observations.ScrapeIntervalMS, time.Millisecond)
	if scrape < time.Millisecond || scrape%time.Millisecond != 0 {
		return d, ErrComposeDeployment
	}
	seenPorts := map[uint16]bool{}
	ports := append([]uint16{o.RouterPort, o.RouterAdminPort, o.ClockPort, o.PrometheusPort, o.GrafanaPort}, o.ReplicaAdminPorts...)
	for _, p := range ports {
		if p == 0 || seenPorts[p] {
			return d, ErrComposeDeployment
		}
		seenPorts[p] = true
	}
	services := map[string]any{}
	reserved := map[string]bool{"router": true, "generator": true, "clock-relay": true, "prometheus": true, "grafana": true}
	for _, e := range c.Replicas.Endpoints {
		if !dockerServiceName.MatchString(e.ID) || reserved[e.ID] || strings.TrimRight(e.URL, "/") != "http://"+e.ID+":8080" {
			return d, ErrComposeDeployment
		}
	}
	bind := func(source, target string, readonly bool) any {
		return map[string]any{"type": "bind", "source": filepath.ToSlash(source), "target": target, "read_only": readonly}
	}
	port := func(host uint16, container int) string { return fmt.Sprintf("127.0.0.1:%d:%d", host, container) }
	origin := func(p uint16) string { return fmt.Sprintf("http://127.0.0.1:%d", p) }
	service := func(role, image string, r ResourceConfig, networks []string) map[string]any {
		return map[string]any{"image": image, "platform": "linux/amd64", "user": fmt.Sprintf("%d:%d", o.AppUID, o.AppGID), "read_only": true, "cap_drop": []string{"ALL"}, "security_opt": []string{"no-new-privileges:true"}, "restart": "no", "pids_limit": 128, "stop_grace_period": "10s", "cpuset": r.CPUs, "mem_limit": int64(r.MemoryMB) * 1024 * 1024, "environment": map[string]string{"GOMAXPROCS": strconv.Itoa(r.GOMAXPROCS)}, "labels": map[string]string{"io.arr.run-id": run, "io.arr.role": role}, "logging": map[string]any{"driver": "json-file"}, "networks": networks, "tmpfs": []string{"/tmp"}}
	}
	configMount := func() any { return bind(filepath.Join(o.Directory, "input"), "/data", true) }
	router := service("router", o.AppImage, c.Resources.Router, []string{"data"})
	router["entrypoint"] = []string{"/router"}
	router["ports"] = []string{port(o.RouterPort, 8080), port(o.RouterAdminPort, 9080)}
	router["volumes"] = []any{configMount(), bind(filepath.Join(o.Directory, "staging"), "/out", false)}
	a := []string{"--config=/data/resolved-config.json", "--run-id=" + run, "--listen=0.0.0.0:8080", "--admin-listen=0.0.0.0:9080", "--trace-file=/out/policy-traces.jsonl", "--health-file=/out/health-events.jsonl"}
	var promTargets []string
	for i, e := range c.Replicas.Endpoints {
		p := service("replica", o.AppImage, c.Resources.Replica, []string{"data"})
		p["entrypoint"] = []string{"/replica"}
		p["ports"] = []string{port(o.ReplicaAdminPorts[i], 9081)}
		p["volumes"] = []any{configMount()}
		p["command"] = []string{"--config=/data/resolved-config.json", "--run-id=" + run, "--id=" + e.ID, "--listen=0.0.0.0:8080", "--admin-listen=0.0.0.0:9081"}
		if o.StudyCPause && e.ID == "replica-4" {
			p["command"] = append(p["command"].([]string), "--research-pause")
		}
		services[e.ID] = p
		d.Targets = append(d.Targets, AdminTarget{ID: e.ID, Origin: origin(o.ReplicaAdminPorts[i])})
		a = append(a, "--replica-admin="+e.ID+"=http://"+e.ID+":9081")
		promTargets = append(promTargets, e.ID+":9081")
	}
	router["command"] = a
	services["router"] = router
	g := service("generator", o.Images.Generator, c.Resources.Generator, []string{"data", "clock"})
	g["command"] = generatorArgs()
	g["volumes"] = []any{configMount(), bind(filepath.Join(o.Directory, "input", "load"), "/work/load", true)}
	g["environment"] = map[string]string{"GOMAXPROCS": strconv.Itoa(c.Resources.Generator.GOMAXPROCS), "ARR_LOAD_PLAN": "/data/load-plan.json", "ARR_CLOCK_ENDPOINT": "http://clock-relay:9082/clock/v1/probe", "ARR_CLOCK_TOKEN": "${ARR_CLOCK_TOKEN:?required}"}
	if o.MonotonicReference != nil {
		g["entrypoint"] = []string{"/arr-k6"}
		g["command"] = monotonicGeneratorArgs()
		g["volumes"] = append(g["volumes"].([]any), bind(o.MonotonicReference.Path, "/arr-k6", true))
		env := g["environment"].(map[string]string)
		env["ARR_MONOTONIC_BOUND"] = "1"
		env["ARR_CLOCK_ENDPOINT"] = "http://clock-relay:9082/clock/v1/monotonic-probe"
	}
	services["generator"] = g
	h := service("clock-relay", o.AppImage, o.AuxiliaryResources, []string{"clock", "control"})
	h["entrypoint"] = []string{"/clock-relay"}
	h["ports"] = []string{port(o.ClockPort, 9083)}
	h["command"] = []string{"--run-id=" + run, "--max-duration=" + o.Lifetime.String()}
	if o.MonotonicReference != nil {
		h["command"] = append(h["command"].([]string), "--clock-source="+monotonicProducerSource)
	}
	h["environment"] = map[string]string{"GOMAXPROCS": strconv.Itoa(o.AuxiliaryResources.GOMAXPROCS), "ARR_CLOCK_TOKEN": "${ARR_CLOCK_TOKEN:?required}"}
	services["clock-relay"] = h
	prom := service("prometheus", o.Images.Prometheus, o.AuxiliaryResources, []string{"data"})
	prom["user"] = "65534:65534"
	prom["ports"] = []string{port(o.PrometheusPort, 9090)}
	prom["tmpfs"] = []string{"/prometheus:uid=65534,gid=65534"}
	prom["volumes"] = []any{bind(filepath.Join(o.Directory, "input", "prometheus.json"), "/etc/prometheus/prometheus.yml", true)}
	services["prometheus"] = prom
	graf := service("grafana", o.Images.Grafana, o.AuxiliaryResources, []string{"data"})
	graf["user"] = "472:0"
	graf["ports"] = []string{port(o.GrafanaPort, 3000)}
	graf["tmpfs"] = []string{"/var/lib/grafana:uid=472,gid=0"}
	graf["environment"] = map[string]string{"GOMAXPROCS": strconv.Itoa(o.AuxiliaryResources.GOMAXPROCS), "GF_AUTH_ANONYMOUS_ENABLED": "true", "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer", "GF_AUTH_DISABLE_LOGIN_FORM": "true", "GF_ANALYTICS_REPORTING_ENABLED": "false", "GF_ANALYTICS_CHECK_FOR_UPDATES": "false", "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES": "false"}
	graf["volumes"] = []any{bind(filepath.Join(o.SourceRoot, "observability", "grafana", "provisioning"), "/etc/grafana/provisioning", true), bind(filepath.Join(o.SourceRoot, "observability", "grafana", "dashboards"), "/var/lib/grafana/dashboards", true)}
	services["grafana"] = graf
	network := func(kind string, internal bool) any {
		return map[string]any{"name": o.Project + "-" + kind, "internal": internal, "labels": map[string]string{"io.arr.run-id": run}}
	}
	spec := map[string]any{"services": services, "networks": map[string]any{"data": network("data", false), "clock": network("clock", true), "control": network("control", false)}}
	d.JSON, err = json.Marshal(spec)
	if err != nil {
		return d, errors.Join(ErrComposeDeployment, err)
	}
	d.PrometheusJSON, err = json.Marshal(map[string]any{"global": map[string]string{"scrape_interval": scrape.String()}, "scrape_configs": []any{map[string]any{"job_name": "router", "static_configs": []any{map[string]any{"targets": []string{"router:9080"}}}}, map[string]any{"job_name": "replica", "static_configs": []any{map[string]any{"targets": promTargets}}}}})
	if err != nil {
		return d, errors.Join(ErrComposeDeployment, err)
	}
	d.RouterOrigin, d.RouterAdminOrigin, d.ClockOrigin, d.ConfigSHA256 = origin(o.RouterPort), origin(o.RouterAdminPort), origin(o.ClockPort), s.ConfigSHA256
	return d, nil
}
