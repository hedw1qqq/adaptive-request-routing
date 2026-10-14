package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
)

func runtimeFetcherFixture(t *testing.T) (*ComposeOwner, *fakeDocker, runtimeProbeTarget) {
	t.Helper()
	target, doc := runtimeReplyFixture()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(doc)
	}))
	t.Cleanup(server.Close)
	opts, fake := dockerFixture()
	target.Binding = opts.Bindings[0]
	target.Binding.AdminOrigin = server.URL
	opts.RunID = "test_run"
	opts.Bindings[0] = target.Binding
	u, _ := url.Parse(server.URL)
	state := fake.states[target.Binding.ContainerID]
	state.RunID = opts.RunID
	state.AdminBindings[0].HostPort = u.Port()
	fake.states[state.ID] = state
	target.ImageID = state.ImageID
	// The second binding is irrelevant to these focused fetch tests.
	opts.Bindings = opts.Bindings[:1]
	processes, e := newOwnedDocker(context.Background(), opts, fake.invoke)
	if e != nil {
		t.Fatal(e)
	}
	return &ComposeOwner{daemon: processes, processes: processes, opts: ComposeOwnerOptions{RunID: opts.RunID}, generations: map[string]string{target.Component: state.StartedUTC}}, fake, target
}

func TestRuntimeFetcherRejectsExternalGenerationAndAcceptsOwnedStart(t *testing.T) {
	owner, fake, target := runtimeFetcherFixture(t)
	fetch, closeHTTP := newRuntimeProbeFetcher(owner, time.Second)
	defer closeHTTP()
	state := fake.states[target.Binding.ContainerID]
	state.StartedUTC = "2026-10-10T12:00:03Z"
	fake.states[state.ID] = state
	if p, e := fetch(context.Background(), target); !errors.Is(e, ErrDockerState) || p.Observation != nil {
		t.Fatalf("external generation accepted: %+v %v", p, e)
	}
	// Restore the original bound generation, then use the real verified control transition.
	state.StartedUTC = owner.processes.targets[target.Component].startedUTC.Load().(string)
	fake.states[state.ID] = state
	owner.processes.invoke = func(ctx context.Context, args []string) ([]byte, error) {
		b, e := fake.invoke(ctx, args)
		if len(args) > 3 && args[3] == "start" && e == nil {
			s := fake.states[state.ID]
			u, _ := url.Parse(target.Binding.AdminOrigin)
			s.AdminBindings[0].HostPort = u.Port()
			fake.states[state.ID] = s
		}
		return b, e
	}
	if e := owner.processes.Stop(context.Background(), target.Component); e != nil {
		t.Fatal(e)
	}
	if e := owner.processes.Start(context.Background(), target.Component); e != nil {
		t.Fatal(e)
	}
	state = fake.states[state.ID]
	u, _ := url.Parse(target.Binding.AdminOrigin)
	state.AdminBindings[0].HostPort = u.Port()
	fake.states[state.ID] = state
	if p, e := fetch(context.Background(), target); e != nil || p.Observation == nil {
		t.Fatalf("owned start rejected: %+v %v", p, e)
	}
}

func TestRuntimeFetcherReceiptPrecedesPostInspection(t *testing.T) {
	owner, fake, target := runtimeFetcherFixture(t)
	inspections := 0
	var postStarted time.Time
	fake.hook = func(args []string) {
		if len(args) > 3 && args[2] == "container" && args[3] == "inspect" {
			inspections++
			if inspections == 2 {
				postStarted = time.Now()
				time.Sleep(20 * time.Millisecond)
			}
		}
	}
	fetch, closeHTTP := newRuntimeProbeFetcher(owner, time.Second)
	defer closeHTTP()
	p, e := fetch(context.Background(), target)
	if e != nil || p.Observation == nil {
		t.Fatal(e)
	}
	if p.sentAt.IsZero() || p.receivedAt.Before(p.sentAt) || p.receivedAt.After(postStarted) {
		t.Fatalf("HTTP receipt includes post-inspect latency: sent=%v receipt=%v post=%v", p.sentAt, p.receivedAt, postStarted)
	}
}

func TestRuntimeFetcherOwnedTransitionIsUnknown(t *testing.T) {
	owner, _, target := runtimeFetcherFixture(t)
	owner.processes.targets[target.Component].busy.Store(true)
	fetch, closeHTTP := newRuntimeProbeFetcher(owner, time.Second)
	defer closeHTTP()
	p, e := fetch(context.Background(), target)
	if e != nil || p.Failure == nil || *p.Failure != "owned_transition" || p.Observation != nil {
		t.Fatalf("transition trusted or made fatal: failure=%v error=%v", p.Failure, e)
	}
}

func runtimeReplyFixture() (runtimeProbeTarget, observability.RuntimeRecord) {
	target := runtimeSamplerFixture().Targets[0]
	cpus, kernel, version := "0", "6-test", "v2"
	limit, rss, ram, cpucount := uint64(1<<20), uint64(1024), uint64(1<<30), uint64(2)
	cpu, load := .25, .1
	return target, observability.RuntimeRecord{SchemaVersion: 1, ProtocolVersion: 2, Kind: "linux_runtime_observation", RunID: "test_run", Component: target.Component, BootID: strings.Repeat("a", 32), ObservedUTC: time.Now().UTC().Format(time.RFC3339Nano), GoVersion: "go1.27.2", GOOS: "linux", GOARCH: "amd64", GOMAXPROCS: 1, ProcessCPUSeconds: &cpu,
		RuntimeObservation: observability.RuntimeObservation{ProcessAllowedCPUs: &cpus, ProcessRSSBytes: &rss, CgroupEffectiveCPUs: &cpus, CgroupMemoryLimitBytes: &limit, CgroupMemoryCurrentBytes: &rss, CgroupCPUSeconds: &cpu, CgroupThrottledSeconds: &cpu, HostLoad: &load, HostRAMBytes: &ram, HostLogicalCPUs: &cpucount, CPUModel: &kernel, Kernel: &kernel, CgroupVersion: &version, Reasons: map[string]string{}}}
}
func TestDecodeRuntimeReplyIdentityAndResources(t *testing.T) {
	target, doc := runtimeReplyFixture()
	body, _ := json.Marshal(doc)
	if _, err := decodeRuntimeReply(body, "test_run", target); err != nil {
		t.Fatal(err)
	}
	for _, change := range []func(*observability.RuntimeRecord){func(d *observability.RuntimeRecord) { d.RunID = "foreign" }, func(d *observability.RuntimeRecord) { d.Component = "router" }, func(d *observability.RuntimeRecord) { d.GOMAXPROCS = 2 }, func(d *observability.RuntimeRecord) { n := uint64(2); d.CgroupMemoryLimitBytes = &n }, func(d *observability.RuntimeRecord) { d.ResearchResults = true }, func(d *observability.RuntimeRecord) { v := "1"; d.CgroupEffectiveCPUs = &v }} {
		bad := doc
		change(&bad)
		b, _ := json.Marshal(bad)
		if _, e := decodeRuntimeReply(b, "test_run", target); e == nil {
			t.Fatal("invalid runtime response accepted")
		}
	}
}
func TestDecodeRuntimeReplyStrictBoundsAndUnknown(t *testing.T) {
	target, doc := runtimeReplyFixture()
	doc.CgroupMemoryLimitBytes = nil
	doc.Reasons = map[string]string{"cgroup_memory_limit_bytes": "unlimited"}
	body, _ := json.Marshal(doc)
	if _, e := decodeRuntimeReply(body, "test_run", target); e != nil {
		t.Fatal("explicit unknown discarded", e)
	}
	for _, b := range [][]byte{append(body, []byte(" {}")...), []byte(strings.Repeat("x", 32769)), []byte("{\"schema_version\":1,\"schema_version\":1}"), []byte{0xff}} {
		if _, e := decodeRuntimeReply(b, "test_run", target); e == nil {
			t.Fatal("malformed/bounded response accepted")
		}
	}
}
