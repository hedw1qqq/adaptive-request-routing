package experiment

import (
	"context"
	"errors"
	"sync/atomic"
	"time"
)

type engineGeneratorState struct {
	busy       bool
	generation string
}

type engineCollectionMetadata struct {
	apiInspectionMetadata
	SchemaVersion    int                 `json:"schema_version"`
	ProtocolVersion  int                 `json:"protocol_version"`
	Kind             string              `json:"kind"`
	RunID            string              `json:"run_id"`
	Project          string              `json:"project"`
	OriginUTC        string              `json:"origin_utc"`
	IntervalNS       int64               `json:"interval_ns"`
	RequestTimeoutNS int64               `json:"request_timeout_ns"`
	Targets          []engineStatsTarget `json:"targets"`
	CPUScope         string              `json:"cpu_scope"`
	MemoryScope      string              `json:"memory_scope"`
	OffsetDefinition string              `json:"offset_definition"`
	ResearchResults  bool                `json:"research_results"`
	RuntimeVerified  bool                `json:"runtime_verified"`
	ResourceVerified bool                `json:"resource_verified"`
}

// Only the atomic value crosses the sole generator Start boundary. The
// sampler never reads ComposeOwner's mutable generation map.
func engineCollectionFetcher(client *engineStatsClient, generations map[string]string, generator *atomic.Pointer[engineGeneratorState]) func(context.Context, engineStatsTarget) (engineStatsRecord, error) {
	return func(ctx context.Context, target engineStatsTarget) (engineStatsRecord, error) {
		generation := generations[target.Component]
		var state *engineGeneratorState
		if target.Component == "generator" {
			state = generator.Load()
			generation = state.generation
			if state.busy {
				r := client.record(target.Component, generation)
				why := "generation_transition"
				r.Failure, r.VerifiedUTC = &why, time.Now().UTC().Format(time.RFC3339Nano)
				return r, nil
			}
		}
		row, err := client.Read(ctx, target.Component, generation)
		if state != nil && errors.Is(err, ErrDockerState) {
			why := ""
			if generation == "" && generator.Load() != state && row.Before != nil && row.Before.Running && row.After == nil && row.RequestPath == "" {
				why = "generation_transition"
			}
			if generation != "" && row.Before != nil && row.After != nil && row.Before.Running && !row.After.Running && row.After.Status == "exited" && row.Before.StartedUTC == generation && row.After.StartedUTC == generation {
				why = "generation_stopped"
			}
			if why != "" {
				row.Failure = &why
				return row, nil
			}
		}
		return row, err
	}
}

func startComposeEngineRuntime(ctx context.Context, owner *ComposeOwner, c Config, a *runArtifacts, origin time.Time, fatal context.CancelFunc) (*engineSampler, *atomic.Pointer[engineGeneratorState], func(), error) {
	interval, e := duration(c.Observations.ScrapeIntervalMS, time.Millisecond)
	if e != nil {
		return nil, nil, nil, e
	}
	targets, generations := []engineStatsTarget{}, map[string]string{}
	for _, component := range []string{"generator", "clock-relay", "prometheus", "grafana"} {
		targets = append(targets, engineStatsTarget{Component: component, ContainerID: owner.containers[component], ImageID: owner.expected[component], Role: component})
		generations[component] = owner.generations[component]
	}
	client, e := newEngineStatsClient(ctx, owner.daemon, targets)
	if e != nil {
		return nil, nil, nil, e
	}
	state := &atomic.Pointer[engineGeneratorState]{}
	state.Store(&engineGeneratorState{})
	meta := engineCollectionMetadata{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_engine_collection", RunID: owner.opts.RunID, Project: owner.opts.Deployment.Project, OriginUTC: origin.UTC().Format(time.RFC3339Nano), IntervalNS: int64(interval), RequestTimeoutNS: int64(5 * time.Second), Targets: targets, CPUScope: "container_cgroup", MemoryScope: "container_cgroup_including_cache", OffsetDefinition: "runner_monotonic_finished_since_receipt_start"}
	meta.apiInspectionMetadata = client.inspectionMetadata()
	if e = a.writeJSON("engine-collection.json", meta, true); e != nil {
		client.Close()
		return nil, nil, nil, e
	}
	s, e := startEngineSampler(ctx, engineSamplerOptions{RunID: meta.RunID, Project: meta.Project, Origin: origin, Interval: interval, Targets: targets, Fetch: engineCollectionFetcher(client, generations, state), RecordProbe: func(p engineCollectionProbe) error { return a.writeJSON("engine-probes.jsonl", p, false) }, RecordSample: func(p engineResourceSample) error { return a.writeJSON("engine-resource-samples.jsonl", p, false) }, RecordSummary: func(p engineCollectionSummary) error { return a.writeJSON("engine-summary.json", p, true) }, FatalCancel: fatal})
	if e != nil {
		client.Close()
		return nil, nil, nil, e
	}
	return s, state, client.Close, nil
}
