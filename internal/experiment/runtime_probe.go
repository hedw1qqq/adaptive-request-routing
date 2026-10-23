package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

var runtimeCompilerVersion = regexp.MustCompile(`^go[0-9]+\.[0-9]+\.[0-9]+$`)

func decodeRuntimeReply(body []byte, runID string, target runtimeProbeTarget) (*observability.RuntimeRecord, error) {
	if len(body) == 0 || len(body) > 32768 || !utf8.Valid(body) {
		return nil, ErrRuntimeCollection
	}
	v, e := strictJSON(body)
	if e != nil || schemas.Validate("runtime-observation", v) != nil {
		return nil, ErrRuntimeCollection
	}
	var record observability.RuntimeRecord
	if json.Unmarshal(body, &record) != nil {
		return nil, ErrRuntimeCollection
	}
	if record.RunID != runID || record.Component != target.Component || record.GOOS != "linux" || record.GOARCH != "amd64" || !runtimeCompilerVersion.MatchString(record.GoVersion) || !validUTC(record.ObservedUTC) || record.GOMAXPROCS != target.Resources.GOMAXPROCS || record.ResearchResults {
		return nil, ErrRuntimeCollection
	}
	if record.CgroupVersion != nil && *record.CgroupVersion != "v1" && *record.CgroupVersion != "v2" {
		return nil, ErrRuntimeCollection
	}
	expected, e := observability.CanonicalRuntimeCPUSet(target.Resources.CPUs)
	if e != nil {
		return nil, ErrRuntimeCollection
	}
	for _, actual := range []*string{record.ProcessAllowedCPUs, record.CgroupEffectiveCPUs} {
		if actual != nil {
			cpus, e := observability.CanonicalRuntimeCPUSet(*actual)
			if e != nil || cpus != expected {
				return nil, ErrRuntimeCollection
			}
		}
	}
	if record.CgroupMemoryLimitBytes != nil && *record.CgroupMemoryLimitBytes != uint64(target.Resources.MemoryMB)*(1<<20) {
		return nil, ErrRuntimeCollection
	}
	m := v.(map[string]any)
	groups := map[string]string{"process_rss_bytes": "process_status", "process_allowed_cpus": "process_status", "cpu_model": "cpuinfo", "host_logical_cpus": "cpuinfo", "cgroup_version": "cgroup_layout", "cgroup_effective_cpus": "cgroup_layout", "cgroup_memory_limit_bytes": "cgroup_layout", "cgroup_memory_current_bytes": "cgroup_layout", "cgroup_cpu_seconds": "cgroup_cpu_stat", "cgroup_throttled_seconds": "cgroup_cpu_stat"}
	if record.CgroupVersion != nil && *record.CgroupVersion == "v1" {
		groups["cgroup_cpu_seconds"] = "cgroup_layout"
	}
	fields := []string{"process_cpu_seconds", "process_rss_bytes", "process_allowed_cpus", "cgroup_effective_cpus", "cgroup_memory_limit_bytes", "cgroup_memory_current_bytes", "cgroup_cpu_seconds", "cgroup_throttled_seconds", "host_load", "host_ram_bytes", "host_logical_cpus", "cpu_model", "kernel", "cgroup_version"}
	for _, field := range fields {
		if m[field] == nil {
			if record.Reasons[field] == "" && record.Reasons[groups[field]] == "" && !(strings.HasPrefix(field, "cgroup_") && record.Reasons["cgroup_layout"] != "") {
				return nil, ErrRuntimeCollection
			}
		} else if record.Reasons[field] != "" {
			return nil, ErrRuntimeCollection
		}
	}
	for field, group := range groups {
		if record.Reasons[group] != "" && m[field] != nil {
			return nil, ErrRuntimeCollection
		}
	}
	return &record, nil
}

func newRuntimeProbeFetcher(owner *ComposeOwner, timeout time.Duration) (func(context.Context, runtimeProbeTarget) (runtimeProbe, error), func()) {
	return newRuntimeProbeFetcherInspect(owner, timeout, func(ctx context.Context, target *ownedDockerTarget) (dockerInspection, error) {
		if err := owner.daemon.verifyDaemon(ctx); err != nil {
			return dockerInspection{}, err
		}
		return owner.daemon.inspect(ctx, target)
	})
}

func newRuntimeProbeFetcherInspect(owner *ComposeOwner, timeout time.Duration, snapshot func(context.Context, *ownedDockerTarget) (dockerInspection, error)) (func(context.Context, runtimeProbeTarget) (runtimeProbe, error), func()) {
	daemon, runID := owner.daemon, owner.opts.RunID
	// Copy initial generations before collection begins. Only the replica
	// controller's atomic generation/busy markers may subsequently change.
	generations := make(map[string]string, len(owner.generations))
	for component, generation := range owner.generations {
		generations[component] = generation
	}
	processes := owner.processes
	generation := func(target runtimeProbeTarget) (string, error) {
		expected := generations[target.Component]
		if processes != nil {
			if process := processes.targets[target.Component]; process != nil {
				if process.busy.Load() {
					return "", ErrDockerBusy
				}
				expected = process.startedUTC.Load().(string)
				if process.busy.Load() {
					return "", ErrDockerBusy
				}
			}
		}
		if expected == "" {
			return "", ErrDockerState
		}
		return expected, nil
	}
	transport := &http.Transport{DisableKeepAlives: true, DisableCompression: true, MaxResponseHeaderBytes: 4096, ResponseHeaderTimeout: timeout}
	client := &http.Client{Transport: transport, Timeout: timeout, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	inspect := func(ctx context.Context, target runtimeProbeTarget) (dockerInspection, error) {
		priorGeneration, e := generation(target)
		if e != nil {
			return dockerInspection{}, e
		}
		owned := &ownedDockerTarget{binding: target.Binding, imageID: target.ImageID}
		s, e := snapshot(ctx, owned)
		if e != nil {
			return s, e
		}
		role := "replica"
		if target.Component == "router" {
			role = "router"
		}
		if s.Role != role {
			return s, ErrDockerOwnership
		}
		validated := s
		validated.Role = "replica"
		if e := daemon.validate(owned, validated); e != nil {
			return s, e
		}
		currentGeneration, e := generation(target)
		if e != nil {
			return s, e
		}
		if currentGeneration != priorGeneration {
			return s, ErrDockerBusy
		}
		if s.StartedUTC != currentGeneration {
			return s, ErrDockerState
		}
		return s, nil
	}
	fetch := func(ctx context.Context, target runtimeProbeTarget) (p runtimeProbe, result error) {
		before, e := inspect(ctx, target)
		if before.ID != "" {
			p.Before = &before
		}
		if e != nil {
			if errors.Is(e, ErrDockerBusy) {
				why := "owned_transition"
				p.Failure = &why
				return p, nil
			}
			return p, e
		}
		if !before.Running {
			why := "container_not_running"
			p.Failure = &why
			return p, nil
		}
		request, e := http.NewRequestWithContext(ctx, http.MethodGet, target.Binding.AdminOrigin+"/admin/v1/runtime", nil)
		if e != nil {
			return p, ErrRuntimeCollection
		}
		p.sentAt = time.Now()
		response, e := client.Do(request)
		if e != nil {
			p.receivedAt = time.Now()
			why := "http_unavailable"
			p.Failure = &why
			return p, nil
		}
		defer response.Body.Close()
		status, contentType := response.StatusCode, response.Header.Get("Content-Type")
		p.HTTPStatus = &status
		p.ContentType = &contentType
		body, e := io.ReadAll(io.LimitReader(response.Body, 32769))
		p.receivedAt = time.Now()
		p.Payload = body
		if e != nil {
			why := "http_unavailable"
			p.Failure = &why
			return p, nil
		}
		if len(body) > 32768 {
			return p, ErrRuntimeCollection
		}
		if response.StatusCode != http.StatusOK {
			why := "http_unavailable"
			p.Failure = &why
			return p, nil
		}
		content, _, e := mime.ParseMediaType(response.Header.Get("Content-Type"))
		if e != nil || content != "application/json" {
			return p, ErrRuntimeCollection
		}
		observation, e := decodeRuntimeReply(body, runID, target)
		if e != nil {
			return p, e
		}
		after, e := inspect(ctx, target)
		if after.ID != "" {
			p.After = &after
		}
		if e != nil {
			if errors.Is(e, ErrDockerBusy) {
				why := "owned_transition"
				p.Failure = &why
				return p, nil
			}
			return p, e
		}
		if !after.Running || after.StartedUTC != before.StartedUTC {
			why := "generation_changed"
			p.Failure = &why
			return p, nil
		}
		p.Observation = observation
		return p, nil
	}
	return fetch, transport.CloseIdleConnections
}
