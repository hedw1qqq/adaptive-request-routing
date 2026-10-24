package experiment

import (
	"context"
	"errors"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func engineSamplerFixture() engineSamplerOptions {
	target := engineStatsTarget{Component: "generator", ContainerID: strings.Repeat("a", 64), ImageID: "sha256:" + strings.Repeat("b", 64), Role: "generator"}
	return engineSamplerOptions{RunID: "test_run", Project: "arr-run-" + strings.Repeat("a", 12), Origin: time.Now(), Interval: time.Hour, Targets: []engineStatsTarget{target},
		Fetch: func(context.Context, engineStatsTarget) (engineStatsRecord, error) {
			cpu, usage := 1.25, uint64(8192)
			return engineStatsRecord{Target: target, Values: &engineStatsValues{CPUSeconds: &cpu, MemoryUsageBytes: &usage}}, nil
		}, RecordProbe: func(engineCollectionProbe) error { return nil }, RecordSample: func(engineResourceSample) error { return nil }, RecordSummary: func(engineCollectionSummary) error { return nil }}
}

func TestEngineSamplerProjectionAndJoinedFinal(t *testing.T) {
	o := engineSamplerFixture()
	var probes []engineCollectionProbe
	var samples []engineResourceSample
	var summary engineCollectionSummary
	o.RecordProbe = func(v engineCollectionProbe) error { probes = append(probes, v); return nil }
	o.RecordSample = func(v engineResourceSample) error { samples = append(samples, v); return nil }
	o.RecordSummary = func(v engineCollectionSummary) error { summary = v; return nil }
	s, e := startEngineSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	if len(probes) != 2 || len(samples) != 2 || probes[0].Phase != "initial" || probes[1].Phase != "final" || summary.Status != "closed" || summary.ProbeCount != 2 {
		t.Fatal("missing initial/final/join", probes, summary)
	}
	if samples[0].CPUSeconds == nil || *samples[0].CPUSeconds != 1.25 || samples[0].RSSBytes != nil || samples[0].CgroupMemoryUsageBytes == nil || *samples[0].CgroupMemoryUsageBytes != 8192 || samples[0].Reasons["rss_bytes"] != "not_observed" || samples[0].OffsetNS != probes[0].FinishedOffsetNS {
		t.Fatal("mixed domains/projection", samples[0])
	}
}

func TestEngineSamplerCancelInflightAndFatalRecorder(t *testing.T) {
	o := engineSamplerFixture()
	o.Interval = time.Millisecond
	entered := make(chan struct{})
	fetch := o.Fetch
	calls := 0
	o.Fetch = func(ctx context.Context, target engineStatsTarget) (engineStatsRecord, error) {
		calls++
		if calls == 2 {
			close(entered)
			<-ctx.Done()
			return engineStatsRecord{Target: target}, ctx.Err()
		}
		return fetch(ctx, target)
	}
	var count atomic.Int64
	o.RecordProbe = func(engineCollectionProbe) error { count.Add(1); return nil }
	s, e := startEngineSampler(context.Background(), o)
	if e != nil {
		t.Fatal(e)
	}
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("periodic never entered")
	}
	if e = s.Close(); e != nil {
		t.Fatal(e)
	}
	before := count.Load()
	if e = s.Close(); e != nil || count.Load() != before {
		t.Fatal("not joined/idempotent", e)
	}
	o = engineSamplerFixture()
	var fatal atomic.Bool
	o.FatalCancel = func() { fatal.Store(true) }
	o.RecordSample = func(engineResourceSample) error { return errors.New("disk") }
	if _, e = startEngineSampler(context.Background(), o); !errors.Is(e, ErrRunArtifacts) || !fatal.Load() {
		t.Fatal("recorder failure not fatal", e)
	}
}

func TestEngineSamplerParentCancellationAndUnavailable(t *testing.T) {
	o := engineSamplerFixture()
	o.Fetch = func(_ context.Context, target engineStatsTarget) (engineStatsRecord, error) {
		why := "not_running"
		return engineStatsRecord{Target: target, Failure: &why}, nil
	}
	var last engineResourceSample
	o.RecordSample = func(v engineResourceSample) error { last = v; return nil }
	ctx, cancel := context.WithCancel(context.Background())
	s, e := startEngineSampler(ctx, o)
	if e != nil {
		t.Fatal(e)
	}
	cancel()
	if e = s.Close(); !errors.Is(e, context.Canceled) {
		t.Fatal("parent cancel lost", e)
	}
	if last.CPUSeconds != nil || last.CgroupMemoryUsageBytes != nil || last.Reasons["cpu_seconds"] != "not_running" {
		t.Fatal("unavailable became zero", last)
	}
}

func TestEngineSamplerSlowBatchSkipsInsteadOfBursting(t *testing.T) {
	o := engineSamplerFixture()
	o.Interval = time.Millisecond
	fetch := o.Fetch
	calls := 0
	entered := make(chan struct{})
	var summary engineCollectionSummary
	o.Fetch = func(ctx context.Context, target engineStatsTarget) (engineStatsRecord, error) {
		calls++
		if calls == 2 {
			time.Sleep(15 * time.Millisecond)
		}
		if calls == 3 {
			close(entered)
		}
		return fetch(ctx, target)
	}
	o.RecordSummary = func(v engineCollectionSummary) error { summary = v; return nil }
	s, err := startEngineSampler(context.Background(), o)
	if err != nil {
		t.Fatal(err)
	}
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("next periodic batch missing")
	}
	if err = s.Close(); err != nil {
		t.Fatal(err)
	}
	if summary.SkippedTicks == 0 {
		t.Fatal("slow batch caught up with bursts")
	}
}

func TestEngineGeneratorTransitionDoesNotQueryOrGuessGeneration(t *testing.T) {
	var publication atomic.Pointer[engineGeneratorState]
	var transition atomic.Pointer[engineGeneratorState]
	client, fake, generation, calls := engineStatsHTTPFixture(t, "normal", func() {
		if next := transition.Load(); next != nil {
			publication.Store(next)
		}
	})
	target := client.targets["replica-1"]
	delete(client.targets, "replica-1")
	target.Component, target.Role = "generator", "generator"
	client.targets["generator"] = target
	fake.mu.Lock()
	state := fake.states[target.ContainerID]
	state.Service, state.Role = "generator", "generator"
	fake.states[target.ContainerID] = state
	fake.mu.Unlock()
	publication.Store(&engineGeneratorState{busy: true})
	fetch := engineCollectionFetcher(client, map[string]string{}, &publication)
	row, err := fetch(context.Background(), target)
	if err != nil || row.Values != nil || row.Failure == nil || *row.Failure != "generation_transition" || row.RequestPath != "" || calls.Load() != 0 {
		t.Fatal("transition queried/guessed", err, row)
	}
	publication.Store(&engineGeneratorState{generation: generation})
	row, err = fetch(context.Background(), target)
	if err != nil || row.Values == nil || row.ExpectedGeneration != generation || calls.Load() != 1 {
		t.Fatal("verified generation not published", err)
	}
	publication.Store(&engineGeneratorState{})
	if _, err = fetch(context.Background(), target); !errors.Is(err, ErrDockerState) {
		t.Fatal("unregistered running generation adopted", err)
	}
	transition.Store(&engineGeneratorState{generation: generation})
	row, err = fetch(context.Background(), target)
	if err != nil || row.Values != nil || row.Failure == nil || *row.Failure != "generation_transition" || row.Before == nil || !row.Before.Running || calls.Load() != 1 {
		t.Fatal("stale created read canceled own legitimate start", err)
	}
}

func TestEngineGeneratorNaturalCompletionIsUnavailableButAuxiliaryStopFails(t *testing.T) {
	for _, component := range []string{"generator", "replica-1"} {
		t.Run(component, func(t *testing.T) {
			client, fake, generation, calls := engineStatsHTTPFixture(t, "stopped")
			target := client.targets["replica-1"]
			delete(client.targets, "replica-1")
			target.Component, target.Role = component, component
			client.targets[component] = target
			fake.mu.Lock()
			state := fake.states[target.ContainerID]
			state.Service, state.Role = component, component
			fake.states[target.ContainerID] = state
			fake.mu.Unlock()
			var publication atomic.Pointer[engineGeneratorState]
			publication.Store(&engineGeneratorState{generation: generation})
			fetch := engineCollectionFetcher(client, map[string]string{component: generation}, &publication)
			row, err := fetch(context.Background(), target)
			if component == "generator" {
				if err != nil || row.Failure == nil || *row.Failure != "generation_stopped" || row.Values != nil || row.Before == nil || row.After == nil || len(row.Body) == 0 {
					t.Fatal("normal completion failed/discarded raw", err)
				}
			} else if !errors.Is(err, ErrDockerState) {
				t.Fatal("auxiliary stop hidden", err)
			}
			if calls.Load() != 1 {
				t.Fatal("retry on lifecycle transition", calls.Load())
			}
		})
	}
}

func TestEngineGeneratorZeroReadRequiresVerifiedStop(t *testing.T) {
	for _, mode := range []string{"stopped_zero_read", "zero_read_running", "zero_read_restarted", "zero_read_foreign", "zero_read_bad_counter"} {
		for _, component := range []string{"generator", "replica-1"} {
			t.Run(mode+"/"+component, func(t *testing.T) {
				client, fake, generation, calls := engineStatsHTTPFixture(t, mode)
				target := client.targets["replica-1"]
				delete(client.targets, "replica-1")
				target.Component, target.Role = component, component
				client.targets[component] = target
				fake.mu.Lock()
				state := fake.states[target.ContainerID]
				state.Service, state.Role = component, component
				fake.states[target.ContainerID] = state
				fake.mu.Unlock()
				var publication atomic.Pointer[engineGeneratorState]
				publication.Store(&engineGeneratorState{generation: generation})
				fetch := engineCollectionFetcher(client, map[string]string{component: generation}, &publication)
				row, err := fetch(context.Background(), target)
				if mode == "stopped_zero_read" && component == "generator" {
					if err != nil || row.Failure == nil || *row.Failure != "generation_stopped" || row.Before == nil || row.After == nil {
						t.Fatal("verified completion became fatal", err, row.Failure)
					}
				} else if err == nil {
					t.Fatal("unverified/malformed or auxiliary stop accepted", mode, component)
				}
				if row.Values != nil || len(row.Body) == 0 || calls.Load() != 1 {
					t.Fatal("invented values, discarded raw, or retry", row.Values, calls.Load())
				}
			})
		}
	}
}
