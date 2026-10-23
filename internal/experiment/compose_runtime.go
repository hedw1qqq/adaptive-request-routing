package experiment

import (
	"context"
	"errors"
	"net/url"
	"sort"
	"time"
)

type runtimeCollectionMetadata struct {
	apiInspectionMetadata
	SchemaVersion    int                  `json:"schema_version"`
	ProtocolVersion  int                  `json:"protocol_version"`
	Kind             string               `json:"kind"`
	RunID            string               `json:"run_id"`
	Project          string               `json:"project"`
	OriginUTC        string               `json:"origin_utc"`
	IntervalNS       int64                `json:"interval_ns"`
	ProbeTimeoutNS   int64                `json:"probe_timeout_ns"`
	HTTPTimeoutNS    int64                `json:"http_timeout_ns"`
	Targets          []runtimeProbeTarget `json:"targets"`
	OffsetDefinition string               `json:"offset_definition"`
	ResearchResults  bool                 `json:"research_results"`
	RuntimeVerified  bool                 `json:"runtime_verified"`
	ResourceVerified bool                 `json:"resource_verified"`
}

func startComposeRuntime(ctx context.Context, owner *ComposeOwner, c Config, a *runArtifacts, origin time.Time, timeout time.Duration, fatal context.CancelFunc) (*runtimeSampler, func(), error) {
	interval, e := duration(c.Observations.ScrapeIntervalMS, time.Millisecond)
	if e != nil {
		return nil, nil, ErrRuntimeCollection
	}
	targets := []runtimeProbeTarget{}
	makeTarget := func(component, admin string, port uint16, resource ResourceConfig) {
		targets = append(targets, runtimeProbeTarget{Component: component, ImageID: owner.expected[component], Resources: resource, Binding: DockerBinding{Target: component, Service: component, ContainerID: owner.containers[component], AdminOrigin: admin, AdminPort: port}})
	}
	makeTarget("router", owner.deployment.RouterAdminOrigin, 9080, c.Resources.Router)
	for _, admin := range owner.deployment.Targets {
		makeTarget(admin.ID, admin.Origin, 9081, c.Resources.Replica)
	}
	sort.Slice(targets, func(i, j int) bool { return targets[i].Component < targets[j].Component })
	for _, target := range targets {
		u, e := url.Parse(target.Binding.AdminOrigin)
		if e != nil || u.Hostname() != "127.0.0.1" {
			return nil, nil, ErrRuntimeCollection
		}
	}
	meta := runtimeCollectionMetadata{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_app_runtime_collection", RunID: owner.opts.RunID, Project: owner.opts.Deployment.Project, OriginUTC: origin.UTC().Format(time.RFC3339Nano), IntervalNS: int64(interval), ProbeTimeoutNS: int64(5 * time.Second), HTTPTimeoutNS: int64(timeout), Targets: targets, OffsetDefinition: "runner_monotonic_receive_since_receipt_start"}
	apiTargets := make([]engineStatsTarget, len(targets))
	for i, t := range targets {
		role := "replica"
		if t.Component == "router" {
			role = "router"
		}
		apiTargets[i] = engineStatsTarget{Component: t.Component, ContainerID: t.Binding.ContainerID, ImageID: t.ImageID, Role: role}
	}
	api, e := newEngineStatsClient(ctx, owner.daemon, apiTargets)
	if e != nil {
		return nil, nil, e
	}
	meta.apiInspectionMetadata = api.inspectionMetadata()
	if e = a.writeJSON("runtime-collection.json", meta, true); e != nil {
		api.Close()
		return nil, nil, e
	}
	fetch, closeRuntimeHTTP := newRuntimeProbeFetcherInspect(owner, timeout, api.inspect)
	closeHTTP := func() { closeRuntimeHTTP(); api.Close() }
	s, e := startRuntimeSampler(ctx, runtimeSamplerOptions{RunID: owner.opts.RunID, Project: owner.opts.Deployment.Project, Origin: origin, Interval: interval, RequestTimeout: 5 * time.Second, Targets: targets, Fetch: fetch,
		RecordProbe: func(p runtimeProbe) error { return a.writeJSON("runtime-probes.jsonl", p, false) }, RecordSample: func(p ResourceSample) error { return a.writeJSON("resource-samples.jsonl", p, false) }, RecordSummary: func(p runtimeCollectionSummary) error { return a.writeJSON("runtime-summary.json", p, true) }, FatalCancel: fatal})
	if e != nil {
		closeHTTP()
		return nil, nil, errors.Join(ErrRunArtifacts, e)
	}
	return s, closeHTTP, nil
}
