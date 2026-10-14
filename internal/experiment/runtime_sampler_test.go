package experiment

import (
	"context"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
)

func runtimeSamplerFixture() runtimeSamplerOptions {
	return runtimeSamplerOptions{RunID: "test_run", Project: "arr-run-" + strings.Repeat("a", 12), Origin: time.Now(), Interval: time.Hour, RequestTimeout: time.Second,
		Targets: []runtimeProbeTarget{{Component: "replica-1", Binding: DockerBinding{Target: "replica-1", Service: "replica-1", ContainerID: strings.Repeat("a", 64), AdminOrigin: "http://127.0.0.1:9999", AdminPort: 9081}, ImageID: "sha256:" + strings.Repeat("b", 64), Resources: ResourceConfig{CPUs: "0", MemoryMB: 1, GOMAXPROCS: 1}}},
		Fetch: func(context.Context, runtimeProbeTarget) (runtimeProbe, error) {
			cpu, rss := .25, uint64(1024)
			return runtimeProbe{Observation: &observability.RuntimeRecord{ProcessCPUSeconds: &cpu, RuntimeObservation: observability.RuntimeObservation{ProcessRSSBytes: &rss}}}, nil
		},
		RecordProbe: func(runtimeProbe) error { return nil }, RecordSample: func(ResourceSample) error { return nil }, RecordSummary: func(runtimeCollectionSummary) error { return nil }}
}
func TestRuntimeSamplerProjectionAndJoin(t *testing.T) {
	o := runtimeSamplerFixture()
	var probes []runtimeProbe
	var samples []ResourceSample
	var summary runtimeCollectionSummary
	o.RecordProbe = func(p runtimeProbe) error { probes = append(probes, p); return nil }
	o.RecordSample = func(r ResourceSample) error { samples = append(samples, r); return nil }
	o.RecordSummary = func(r runtimeCollectionSummary) error { summary = r; return nil }
	s, err := startRuntimeSampler(context.Background(), o)
	if err != nil {
		t.Fatal(err)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	if len(probes) != 2 || len(samples) != 2 || probes[0].Phase != "initial" || probes[1].Phase != "final" || summary.ProbeCount != 2 || summary.Status != "closed" {
		t.Fatalf("missing initial/final/join: %+v %+v", probes, summary)
	}
	if samples[0].CPUSeconds == nil || *samples[0].CPUSeconds != .25 || samples[0].RSSBytes == nil || *samples[0].RSSBytes != 1024 || samples[0].ThrottledSeconds != nil || samples[0].OffsetNS != probes[0].ReceivedOffsetNS {
		t.Fatalf("wrong domains/projection: %+v", samples)
	}
}
func TestRuntimeSamplerUnknownDoesNotInventZero(t *testing.T) {
	o := runtimeSamplerFixture()
	calls := 0
	o.Fetch = func(context.Context, runtimeProbeTarget) (runtimeProbe, error) {
		calls++
		if calls == 1 {
			return runtimeProbe{Observation: &observability.RuntimeRecord{}}, nil
		}
		why := "unavailable"
		return runtimeProbe{Failure: &why}, nil
	}
	var last ResourceSample
	o.RecordSample = func(v ResourceSample) error { last = v; return nil }
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	if last.CPUSeconds != nil || last.RSSBytes != nil || last.ThrottledSeconds != nil || last.HostLoad != nil {
		t.Fatalf("fake zero values: %+v", last)
	}
}
func TestRuntimeSamplerCancellationAndRecorderFailure(t *testing.T) {
	o := runtimeSamplerFixture()
	ctx, cancel := context.WithCancel(context.Background())
	s, e := startRuntimeSampler(ctx, o)
	if e != nil {
		t.Fatal(e)
	}
	cancel()
	if e = s.Close(); !errors.Is(e, context.Canceled) {
		t.Fatalf("parent cancel lost: %v", e)
	}
	o = runtimeSamplerFixture()
	o.RecordSample = func(ResourceSample) error { return errors.New("disk failure") }
	if _, e = startRuntimeSampler(context.Background(), o); !errors.Is(e, ErrRunArtifacts) {
		t.Fatalf("recorder failure not fatal: %v", e)
	}
}
func TestRuntimeSamplerNoCallbacksAfterClose(t *testing.T) {
	o := runtimeSamplerFixture()
	o.Interval = time.Millisecond
	var mu sync.Mutex
	closed := false
	callsAfterClose := 0
	o.RecordProbe = func(runtimeProbe) error {
		mu.Lock()
		defer mu.Unlock()
		if closed {
			callsAfterClose++
		}
		return nil
	}
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	mu.Lock()
	closed = true
	mu.Unlock()
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	mu.Lock()
	defer mu.Unlock()
	if callsAfterClose != 0 {
		t.Fatal("callbacks after close")
	}
}

func TestRuntimeSamplerCloseCancelsInflightAndStillWritesFinal(t *testing.T) {
	o := runtimeSamplerFixture()
	o.Interval = time.Millisecond
	entered := make(chan struct{})
	calls := 0
	o.Fetch = func(ctx context.Context, _ runtimeProbeTarget) (runtimeProbe, error) {
		calls++
		if calls == 2 {
			close(entered)
			<-ctx.Done()
			return runtimeProbe{}, ctx.Err()
		}
		return runtimeProbe{Observation: &observability.RuntimeRecord{}}, nil
	}
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("periodic probe did not start")
	}
	if e = s.Close(); e != nil {
		t.Fatalf("normal close became fatal: %v", e)
	}
	if calls != 3 {
		t.Fatalf("final probe skipped: %d", calls)
	}
}

func TestRuntimeSamplerFatalPeriodicRecorderStopsProducer(t *testing.T) {
	o := runtimeSamplerFixture()
	o.Interval = time.Millisecond
	fatal := make(chan struct{})
	var once sync.Once
	o.FatalCancel = func() { once.Do(func() { close(fatal) }) }
	o.RecordProbe = func(p runtimeProbe) error {
		if p.Phase == "periodic" {
			return errors.New("disk failure")
		}
		return nil
	}
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	select {
	case <-fatal:
	case <-time.After(time.Second):
		t.Fatal("recorder failure did not cancel producer")
	}
	if e = s.Close(); !errors.Is(e, ErrRunArtifacts) || !errors.Is(e, ErrRuntimeCollection) {
		t.Fatalf("fatal recording error lost: %v", e)
	}
}

func TestRuntimeSamplerUsesHTTPReceiptAndSeparateVerificationBound(t *testing.T) {
	o := runtimeSamplerFixture()
	var probes []runtimeProbe
	o.Fetch = func(context.Context, runtimeProbeTarget) (runtimeProbe, error) {
		sent := time.Now()
		received := time.Now()
		time.Sleep(time.Millisecond)
		return runtimeProbe{sentAt: sent, receivedAt: received, Observation: &observability.RuntimeRecord{}}, nil
	}
	o.RecordProbe = func(p runtimeProbe) error { probes = append(probes, p); return nil }
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	for _, p := range probes {
		if p.ReceivedOffsetNS != p.receivedAt.Sub(o.Origin).Nanoseconds() || p.VerifiedOffsetNS <= p.ReceivedOffsetNS ||
			p.UTC != o.Origin.Add(p.receivedAt.Sub(o.Origin)).UTC().Format(time.RFC3339Nano) {
			t.Fatal("HTTP receipt replaced by verification or wall clock")
		}
	}
}

func TestRuntimeSamplerSkipsLateTicksWithoutBurst(t *testing.T) {
	o := runtimeSamplerFixture()
	o.Interval = time.Millisecond
	periodicDone := make(chan struct{})
	calls := 0
	o.Fetch = func(context.Context, runtimeProbeTarget) (runtimeProbe, error) {
		calls++
		if calls == 2 {
			time.Sleep(10 * time.Millisecond)
		}
		return runtimeProbe{Observation: &observability.RuntimeRecord{}}, nil
	}
	o.RecordSample = func(ResourceSample) error {
		if calls == 2 {
			close(periodicDone)
		}
		return nil
	}
	var summary runtimeCollectionSummary
	o.RecordSummary = func(v runtimeCollectionSummary) error { summary = v; return nil }
	s, e := startRuntimeSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	select {
	case <-periodicDone:
	case <-time.After(time.Second):
		t.Fatal("periodic batch missing")
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	if summary.SkippedTicks < 1 {
		t.Fatal("late ticks silently replayed or omitted")
	}
}
