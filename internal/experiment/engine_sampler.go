package experiment

import (
	"context"
	"errors"
	"sync"
	"sync/atomic"
	"time"
)

type engineCollectionProbe struct {
	SchemaVersion     int               `json:"schema_version"`
	ProtocolVersion   int               `json:"protocol_version"`
	Kind              string            `json:"kind"`
	RunID             string            `json:"run_id"`
	Project           string            `json:"project"`
	Component         string            `json:"component"`
	Ordinal           uint64            `json:"ordinal"`
	Phase             string            `json:"phase"`
	ScheduledOffsetNS int64             `json:"scheduled_offset_ns"`
	StartedOffsetNS   int64             `json:"started_offset_ns"`
	FinishedOffsetNS  int64             `json:"finished_offset_ns"`
	UTC               string            `json:"utc"`
	Observation       engineStatsRecord `json:"observation"`
}

// CPU and memory here describe the container cgroup, never an app process.
type engineResourceSample struct {
	SchemaVersion          int               `json:"schema_version"`
	ProtocolVersion        int               `json:"protocol_version"`
	RunID                  string            `json:"run_id"`
	Component              string            `json:"component"`
	OffsetNS               int64             `json:"offset_ns"`
	UTC                    string            `json:"utc"`
	CPUSeconds             *float64          `json:"cpu_seconds"`
	RSSBytes               *uint64           `json:"rss_bytes"`
	ThrottledSeconds       *float64          `json:"throttled_seconds"`
	HostLoad               *float64          `json:"host_load"`
	CgroupMemoryUsageBytes *uint64           `json:"cgroup_memory_usage_bytes"`
	CgroupMemoryLimitBytes *uint64           `json:"cgroup_memory_limit_bytes"`
	Reasons                map[string]string `json:"reasons"`
}

type engineCollectionSummary struct {
	SchemaVersion    int    `json:"schema_version"`
	ProtocolVersion  int    `json:"protocol_version"`
	Kind             string `json:"kind"`
	RunID            string `json:"run_id"`
	Status           string `json:"status"`
	ProbeCount       uint64 `json:"probe_count"`
	UnavailableCount uint64 `json:"unavailable_count"`
	SkippedTicks     uint64 `json:"skipped_ticks"`
	ResearchResults  bool   `json:"research_results"`
}

type engineSamplerOptions struct {
	RunID, Project string
	Origin         time.Time
	Interval       time.Duration
	Targets        []engineStatsTarget
	Fetch          func(context.Context, engineStatsTarget) (engineStatsRecord, error)
	RecordProbe    func(engineCollectionProbe) error
	RecordSample   func(engineResourceSample) error
	RecordSummary  func(engineCollectionSummary) error
	FatalCancel    context.CancelFunc
}

type engineSampler struct {
	parent                  context.Context
	o                       engineSamplerOptions
	cancel                  context.CancelFunc
	done                    chan struct{}
	stop                    sync.Once
	closing                 atomic.Bool
	err                     error
	count, unknown, skipped uint64
}

func startEngineSampler(parent context.Context, o engineSamplerOptions) (*engineSampler, error) {
	if parent == nil || !validControlID(o.RunID) || !dockerProjectName.MatchString(o.Project) || o.Origin.IsZero() || time.Since(o.Origin) < 0 || o.Interval < time.Millisecond || o.Interval > time.Hour || len(o.Targets) < 1 || len(o.Targets) > 4 || o.Fetch == nil || o.RecordProbe == nil || o.RecordSample == nil || o.RecordSummary == nil {
		return nil, ErrRuntimeCollection
	}
	if parent.Err() != nil {
		return nil, parent.Err()
	}
	o.Targets = append([]engineStatsTarget(nil), o.Targets...)
	names, ids := map[string]bool{}, map[string]bool{}
	for _, target := range o.Targets {
		if !validControlID(target.Component) || !dockerFullID.MatchString(target.ContainerID) || !dockerImageID.MatchString(target.ImageID) || target.Role != target.Component || names[target.Component] || ids[target.ContainerID] {
			return nil, ErrRuntimeCollection
		}
		names[target.Component], ids[target.ContainerID] = true, true
	}
	ctx, cancel := context.WithCancel(parent)
	s := &engineSampler{parent: parent, o: o, cancel: cancel, done: make(chan struct{})}
	if e := s.batch(ctx, "initial", time.Since(o.Origin)); e != nil {
		cancel()
		e = s.finish("initial_failed", e)
		if o.FatalCancel != nil {
			o.FatalCancel()
		}
		return nil, e
	}
	go s.run(ctx)
	return s, nil
}

func engineSample(p engineCollectionProbe) engineResourceSample {
	s := engineResourceSample{SchemaVersion: 1, ProtocolVersion: 2, RunID: p.RunID, Component: p.Component, OffsetNS: p.FinishedOffsetNS, UTC: p.UTC, Reasons: map[string]string{"rss_bytes": "not_observed", "host_load": "not_observed"}}
	if v := p.Observation.Values; v != nil {
		s.CPUSeconds, s.ThrottledSeconds = v.CPUSeconds, v.ThrottledSeconds
		s.CgroupMemoryUsageBytes, s.CgroupMemoryLimitBytes = v.MemoryUsageBytes, v.MemoryLimitBytes
	}
	why := "field_unavailable"
	if p.Observation.Failure != nil {
		why = *p.Observation.Failure
	}
	for field, missing := range map[string]bool{"cpu_seconds": s.CPUSeconds == nil, "throttled_seconds": s.ThrottledSeconds == nil, "cgroup_memory_usage_bytes": s.CgroupMemoryUsageBytes == nil, "cgroup_memory_limit_bytes": s.CgroupMemoryLimitBytes == nil} {
		if missing {
			s.Reasons[field] = why
		}
	}
	return s
}

func (s *engineSampler) batch(ctx context.Context, phase string, due time.Duration) error {
	for _, target := range s.o.Targets {
		start := time.Now()
		query, cancel := context.WithTimeout(ctx, 5*time.Second)
		row, err := s.o.Fetch(query, target)
		cancel()
		end := time.Now()
		// Cancellation of the sampler's own query is retained, but not a new
		// transport defect. Parent cancellation still sets the terminal status.
		if ctx.Err() != nil && errors.Is(err, ctx.Err()) {
			err = nil
		}
		if row.Failure != nil || err != nil {
			row.Values = nil
		}
		p := engineCollectionProbe{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_engine_stats_probe", RunID: s.o.RunID, Project: s.o.Project, Component: target.Component, Ordinal: s.count + 1, Phase: phase, ScheduledOffsetNS: int64(due), StartedOffsetNS: start.Sub(s.o.Origin).Nanoseconds(), FinishedOffsetNS: end.Sub(s.o.Origin).Nanoseconds(), UTC: s.o.Origin.Add(end.Sub(s.o.Origin)).UTC().Format(time.RFC3339Nano), Observation: row}
		if e := s.o.RecordProbe(p); e != nil {
			return errors.Join(ErrRunArtifacts, e)
		}
		s.count++
		if row.Values == nil {
			s.unknown++
		}
		if e := s.o.RecordSample(engineSample(p)); e != nil {
			return errors.Join(ErrRunArtifacts, e)
		}
		if err != nil {
			return errors.Join(ErrRuntimeCollection, err)
		}
	}
	return nil
}

func (s *engineSampler) finish(status string, cause error) error {
	summary := engineCollectionSummary{SchemaVersion: 1, ProtocolVersion: 2, Kind: "engine_collection_summary", RunID: s.o.RunID, Status: status, ProbeCount: s.count, UnavailableCount: s.unknown, SkippedTicks: s.skipped}
	if e := s.o.RecordSummary(summary); e != nil {
		return errors.Join(cause, ErrRunArtifacts, e)
	}
	return cause
}

func (s *engineSampler) run(ctx context.Context) {
	defer close(s.done)
	defer s.cancel()
	next := time.Now().Add(s.o.Interval)
	timer := time.NewTimer(time.Until(next))
	defer timer.Stop()
	status := "closed"
loop:
	for {
		select {
		case <-ctx.Done():
			break loop
		case <-timer.C:
			if e := s.batch(ctx, "periodic", next.Sub(s.o.Origin)); e != nil {
				s.err, status = e, "failed"
				break loop
			}
			next = next.Add(s.o.Interval)
			if late := time.Since(next); late >= 0 {
				skips := uint64(late/s.o.Interval) + 1
				s.skipped += skips
				next = next.Add(time.Duration(skips) * s.o.Interval)
			}
			timer.Reset(time.Until(next))
		}
	}
	if s.err == nil {
		if s.parent.Err() != nil {
			status, s.err = "cancelled", s.parent.Err()
		} else if s.closing.Load() {
			final, cancel := context.WithTimeout(s.parent, 25*time.Second)
			s.err = s.batch(final, "final", time.Since(s.o.Origin))
			cancel()
			if s.err != nil {
				status = "failed"
			}
		}
	}
	s.err = s.finish(status, s.err)
	if s.err != nil && !errors.Is(s.err, context.Canceled) && s.o.FatalCancel != nil {
		s.o.FatalCancel()
	}
}

// Close joins every callback before callers may hash or remove owned artifacts.
func (s *engineSampler) Close() error {
	s.stop.Do(func() { s.closing.Store(true); s.cancel() })
	<-s.done
	return s.err
}
