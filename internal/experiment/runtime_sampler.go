package experiment

import (
	"context"
	"errors"
	"net/url"
	"sync"
	"sync/atomic"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
)

var ErrRuntimeCollection = errors.New("runtime: incomplete or invalid collection")

type runtimeProbeTarget struct {
	Component string         `json:"component"`
	Binding   DockerBinding  `json:"binding"`
	ImageID   string         `json:"image_id"`
	Resources ResourceConfig `json:"resources"`
}
type runtimeProbe struct {
	SchemaVersion      int                          `json:"schema_version"`
	ProtocolVersion    int                          `json:"protocol_version"`
	Kind               string                       `json:"kind"`
	RunID              string                       `json:"run_id"`
	Project            string                       `json:"project"`
	Component          string                       `json:"component"`
	Ordinal            uint64                       `json:"ordinal"`
	Phase              string                       `json:"phase"`
	ScheduledOffsetNS  int64                        `json:"scheduled_offset_ns"`
	SentOffsetNS       int64                        `json:"sent_offset_ns"`
	ReceivedOffsetNS   int64                        `json:"received_offset_ns"`
	VerifiedOffsetNS   int64                        `json:"verified_offset_ns"`
	UTC                string                       `json:"utc"`
	Before             *dockerInspection            `json:"container_before"`
	After              *dockerInspection            `json:"container_after"`
	Payload            []byte                       `json:"response_bytes_base64"`
	HTTPStatus         *int                         `json:"http_status"`
	ContentType        *string                      `json:"content_type"`
	Observation        *observability.RuntimeRecord `json:"observation"`
	Failure            *string                      `json:"failure"`
	ResearchResults    bool                         `json:"research_results"`
	sentAt, receivedAt time.Time
}
type ResourceSample struct {
	SchemaVersion    int      `json:"schema_version"`
	ProtocolVersion  int      `json:"protocol_version"`
	RunID            string   `json:"run_id"`
	OffsetNS         int64    `json:"offset_ns"`
	UTC              string   `json:"utc"`
	Component        string   `json:"component"`
	CPUSeconds       *float64 `json:"cpu_seconds"`
	RSSBytes         *uint64  `json:"rss_bytes"`
	ThrottledSeconds *float64 `json:"throttled_seconds"`
	HostLoad         *float64 `json:"host_load"`
}
type runtimeCollectionSummary struct {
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
type runtimeSamplerOptions struct {
	RunID, Project           string
	Origin                   time.Time
	Interval, RequestTimeout time.Duration
	Targets                  []runtimeProbeTarget
	Fetch                    func(context.Context, runtimeProbeTarget) (runtimeProbe, error)
	RecordProbe              func(runtimeProbe) error
	RecordSample             func(ResourceSample) error
	RecordSummary            func(runtimeCollectionSummary) error
	FatalCancel              context.CancelFunc
}
type runtimeSampler struct {
	parent                  context.Context
	o                       runtimeSamplerOptions
	cancel                  context.CancelFunc
	stop                    sync.Once
	done                    chan struct{}
	err                     error
	closing                 atomic.Bool
	count, unknown, skipped uint64
}

func startRuntimeSampler(parent context.Context, o runtimeSamplerOptions) (*runtimeSampler, error) {
	if parent == nil || !validControlID(o.RunID) || !dockerProjectName.MatchString(o.Project) || o.Origin.IsZero() || time.Since(o.Origin) < 0 || o.Interval < time.Millisecond || o.Interval > time.Hour || o.RequestTimeout <= 0 || o.RequestTimeout > 5*time.Second || len(o.Targets) < 1 || len(o.Targets) > 129 || o.Fetch == nil || o.RecordProbe == nil || o.RecordSample == nil || o.RecordSummary == nil {
		return nil, ErrRuntimeCollection
	}
	if parent.Err() != nil {
		return nil, parent.Err()
	}
	o.Targets = append([]runtimeProbeTarget(nil), o.Targets...)
	components, ids, origins := map[string]bool{}, map[string]bool{}, map[string]bool{}
	for _, target := range o.Targets {
		origin, e := controlOrigin(target.Binding.AdminOrigin)
		u, _ := url.Parse(origin)
		if e != nil || u.Hostname() != "127.0.0.1" || u.Port() == "" || !validControlID(target.Component) || target.Binding.Service != target.Component || !dockerFullID.MatchString(target.Binding.ContainerID) || !dockerImageID.MatchString(target.ImageID) || target.Binding.AdminPort == 0 || !validCPUSet(target.Resources.CPUs) || target.Resources.MemoryMB < 1 || target.Resources.GOMAXPROCS < 1 || components[target.Component] || ids[target.Binding.ContainerID] || origins[origin] {
			return nil, ErrRuntimeCollection
		}
		components[target.Component] = true
		ids[target.Binding.ContainerID] = true
		origins[origin] = true
	}
	ctx, cancel := context.WithCancel(parent)
	s := &runtimeSampler{parent: parent, o: o, cancel: cancel, done: make(chan struct{})}
	if err := s.batch(ctx, "initial", time.Since(o.Origin), true); err != nil {
		cancel()
		return nil, errors.Join(ErrRuntimeCollection, s.finish("initial_failed", err))
	}
	go s.run(ctx)
	return s, nil
}

func (s *runtimeSampler) batch(ctx context.Context, phase string, due time.Duration, requireAvailable bool) error {
	for _, target := range s.o.Targets {
		sent := time.Now()
		var p runtimeProbe
		var fetchErr error
		if ctx.Err() != nil {
			why := "cancelled"
			p.Failure = &why
		} else {
			query, cancel := context.WithTimeout(ctx, s.o.RequestTimeout)
			p, fetchErr = s.o.Fetch(query, target)
			cancel()
		}
		verified := time.Now()
		received := verified
		if !p.sentAt.IsZero() {
			sent = p.sentAt
		}
		if !p.receivedAt.IsZero() {
			received = p.receivedAt
		}
		if ctx.Err() != nil && errors.Is(fetchErr, ctx.Err()) {
			why := "cancelled"
			p.Failure = &why
			fetchErr = nil
		}
		if fetchErr != nil && p.Failure == nil {
			why := "invalid_runtime_response"
			p.Failure = &why
		}
		p.SchemaVersion, p.ProtocolVersion, p.Kind = 1, 2, "owned_runtime_probe"
		p.RunID, p.Project, p.Component = s.o.RunID, s.o.Project, target.Component
		p.Ordinal, p.Phase = s.count+1, phase
		p.ScheduledOffsetNS = int64(due)
		p.SentOffsetNS = sent.Sub(s.o.Origin).Nanoseconds()
		p.ReceivedOffsetNS = received.Sub(s.o.Origin).Nanoseconds()
		p.VerifiedOffsetNS = verified.Sub(s.o.Origin).Nanoseconds()
		// Project the retained receipt wall origin using the monotonic interval;
		// later wall-clock adjustments cannot change the sampling timeline.
		p.UTC = s.o.Origin.Add(received.Sub(s.o.Origin)).UTC().Format(time.RFC3339Nano)
		if p.Failure != nil {
			p.Observation = nil
		}
		if err := s.o.RecordProbe(p); err != nil {
			return errors.Join(ErrRunArtifacts, err)
		}
		s.count++
		sample := ResourceSample{SchemaVersion: 1, ProtocolVersion: 2, RunID: s.o.RunID, OffsetNS: p.ReceivedOffsetNS, UTC: p.UTC, Component: target.Component}
		if p.Observation != nil {
			sample.CPUSeconds = p.Observation.ProcessCPUSeconds
			sample.RSSBytes = p.Observation.ProcessRSSBytes
			sample.ThrottledSeconds = p.Observation.CgroupThrottledSeconds
			sample.HostLoad = p.Observation.HostLoad
		} else {
			s.unknown++
		}
		if err := s.o.RecordSample(sample); err != nil {
			return errors.Join(ErrRunArtifacts, err)
		}
		if fetchErr != nil {
			return fetchErr
		}
		if requireAvailable && p.Observation == nil {
			return ErrRuntimeCollection
		}
	}
	return nil
}

func (s *runtimeSampler) finish(status string, cause error) error {
	summary := runtimeCollectionSummary{SchemaVersion: 1, ProtocolVersion: 2, Kind: "runtime_collection_summary", RunID: s.o.RunID, Status: status, ProbeCount: s.count, UnavailableCount: s.unknown, SkippedTicks: s.skipped}
	if err := s.o.RecordSummary(summary); err != nil {
		return errors.Join(cause, ErrRunArtifacts, err)
	}
	return cause
}

func (s *runtimeSampler) run(ctx context.Context) {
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
			if err := s.batch(ctx, "periodic", next.Sub(s.o.Origin), false); err != nil {
				s.err = errors.Join(ErrRuntimeCollection, ErrRunArtifacts, err)
				status = "failed"
				if s.o.FatalCancel != nil {
					s.o.FatalCancel()
				}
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
			status = "cancelled"
			s.err = s.parent.Err()
		} else if s.closing.Load() {
			final, cancel := context.WithTimeout(s.parent, 30*time.Second)
			s.err = s.batch(final, "final", time.Since(s.o.Origin), false)
			cancel()
			if s.err != nil {
				status = "failed"
				s.err = errors.Join(ErrRuntimeCollection, ErrRunArtifacts, s.err)
			}
		}
	}
	s.err = s.finish(status, s.err)
	if s.err != nil && !errors.Is(s.err, context.Canceled) && s.o.FatalCancel != nil {
		s.o.FatalCancel()
	}
}

// Idempotent cancellation and join: the done close publishes err and guarantees
// that the final snapshot/summary callbacks have returned before hashing.
func (s *runtimeSampler) Close() error {
	s.stop.Do(func() { s.closing.Store(true); s.cancel() })
	<-s.done
	return s.err
}
