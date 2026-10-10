package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
	"sync"
	"testing"
	"time"
)

type fakeDocker struct {
	mu               sync.Mutex
	endpoint, daemon string
	states           map[string]dockerInspection
	calls            [][]string
	hook             func([]string)
}

func dockerFixture() (DockerOptions, *fakeDocker) {
	a, b := strings.Repeat("a", 64), strings.Repeat("b", 64)
	opts := DockerOptions{Context: "test-local", Project: "arr-functional-0123456789ab", RunID: "functional_0123456789ab", CommandTimeout: time.Second,
		Bindings: []DockerBinding{{Target: "replica-1", Service: "replica-1", ContainerID: a, AdminOrigin: "http://127.0.0.1:5001", AdminPort: 9081}, {Target: "replica-2", Service: "replica-2", ContainerID: b, AdminOrigin: "http://127.0.0.1:5002", AdminPort: 9081}}}
	f := &fakeDocker{endpoint: "unix:///var/run/docker.sock", daemon: "daemon-test", states: map[string]dockerInspection{}}
	for i, binding := range opts.Bindings {
		f.states[binding.ContainerID] = dockerInspection{ID: binding.ContainerID, Project: opts.Project, Service: binding.Service, RunID: opts.RunID, Role: "replica", Oneoff: "False", Status: "running", Running: true, RestartPolicy: "no", ImageID: "sha256:" + strings.Repeat("c", 64), StartedUTC: "2026-10-10T12:00:00Z", FinishedUTC: "0001-01-01T00:00:00Z", AdminBindings: []DockerPortBinding{{HostIP: "127.0.0.1", HostPort: []string{"5001", "5002"}[i]}}}
	}
	return opts, f
}
func (f *fakeDocker) invoke(ctx context.Context, args []string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	f.calls = append(f.calls, append([]string(nil), args...))
	if f.hook != nil {
		f.hook(args)
	}
	if len(args) < 3 || args[0] != "--context" || args[1] != "test-local" {
		return nil, errors.New("unpinned context")
	}
	args = args[2:]
	if args[0] == "context" {
		return json.Marshal(f.endpoint)
	}
	if args[0] == "info" {
		return json.Marshal(f.daemon)
	}
	id := args[len(args)-1]
	state, ok := f.states[id]
	if !ok {
		return nil, errors.New("missing container")
	}
	switch args[1] {
	case "inspect":
		return json.Marshal(state)
	case "stop":
		state.Running = false
		state.Status = "exited"
		state.FinishedUTC = "2026-10-10T12:00:01Z"
		state.AdminBindings = nil
	case "start":
		state.Running = true
		state.Status = "running"
		state.StartedUTC = "2026-10-10T12:00:02Z"
		state.FinishedUTC = "0001-01-01T00:00:00Z"
		port := "5001"
		if state.Service == "replica-2" {
			port = "5002"
		}
		state.AdminBindings = []DockerPortBinding{{HostIP: "127.0.0.1", HostPort: port}}
	default:
		return nil, errors.New("unexpected operation")
	}
	f.states[id] = state
	return []byte(id + "\n"), nil
}
func (f *fakeDocker) mutations() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	count := 0
	for _, call := range f.calls {
		if len(call) > 3 && call[2] == "container" && (call[3] == "stop" || call[3] == "start") {
			count++
		}
	}
	return count
}

func TestOwnedDockerStopStartAndImmutableBindings(t *testing.T) {
	opts, f := dockerFixture()
	p, err := newOwnedDocker(context.Background(), opts, f.invoke)
	if err != nil {
		t.Fatal(err)
	}
	opts.Bindings[0].ContainerID = strings.Repeat("f", 64)
	before, err := p.Snapshot(context.Background(), "replica-1")
	if err != nil {
		t.Fatal(err)
	}
	if err := p.Stop(context.Background(), "replica-1"); err != nil {
		t.Fatal(err)
	}
	down, err := p.Snapshot(context.Background(), "replica-1")
	if err != nil || down.Running || down.Status != "exited" {
		t.Fatal(down, err)
	}
	if err := p.Stop(context.Background(), "replica-1"); !errors.Is(err, ErrDockerState) {
		t.Fatal("repeated stop", err)
	}
	if err := p.Start(context.Background(), "replica-1"); err != nil {
		t.Fatal(err)
	}
	after, err := p.Snapshot(context.Background(), "replica-1")
	if err != nil || !after.Running || after.StartedUTC == before.StartedUTC || after.ID != before.ID {
		t.Fatal(after, err)
	}
	if err := p.Start(context.Background(), "replica-1"); !errors.Is(err, ErrDockerState) {
		t.Fatal("repeated start", err)
	}
	if f.mutations() != 2 {
		t.Fatal("unexpected replay", f.mutations())
	}
	for _, args := range f.calls {
		if args[2] == "container" && args[3] == "stop" {
			if strings.Join(args[4:], " ") != "--timeout 0 "+strings.Repeat("a", 64) {
				t.Fatal("not exact full-ID stop", args)
			}
		}
	}
}

func TestOwnedDockerRejectsForeignOrUnsafeIdentityBeforeMutation(t *testing.T) {
	for _, kind := range []string{"project", "run", "service", "role", "oneoff", "id", "image", "policy", "port", "wildcard", "paused", "restarting", "not-running", "missing-ports"} {
		t.Run(kind, func(t *testing.T) {
			opts, f := dockerFixture()
			id := opts.Bindings[0].ContainerID
			s := f.states[id]
			switch kind {
			case "project":
				s.Project = "foreign"
			case "run":
				s.RunID = "foreign"
			case "service":
				s.Service = "router"
			case "role":
				s.Role = "router"
			case "oneoff":
				s.Oneoff = "True"
			case "id":
				s.ID = strings.Repeat("d", 64)
			case "image":
				s.ImageID = "unpinned"
			case "policy":
				s.RestartPolicy = "always"
			case "port":
				s.AdminBindings[0].HostPort = "6001"
			case "wildcard":
				s.AdminBindings[0].HostIP = "0.0.0.0"
			case "paused":
				s.Paused = true
			case "restarting":
				s.Restarting = true
			case "not-running":
				s.Running = false
				s.Status = "exited"
			case "missing-ports":
				s.AdminBindings = nil
			}
			f.states[id] = s
			if _, err := newOwnedDocker(context.Background(), opts, f.invoke); err == nil {
				t.Fatal("foreign/unsafe identity accepted")
			}
			if f.mutations() != 0 {
				t.Fatal("constructor changed daemon")
			}
		})
	}
	for _, change := range []func(*DockerOptions){func(o *DockerOptions) { o.Project = "main" }, func(o *DockerOptions) { o.Context = "--host" }, func(o *DockerOptions) { o.RunID = " " }, func(o *DockerOptions) { o.CommandTimeout = 0 }, func(o *DockerOptions) { o.Bindings[0].ContainerID = "replica-1" }, func(o *DockerOptions) { o.Bindings[1].ContainerID = o.Bindings[0].ContainerID }, func(o *DockerOptions) { o.Bindings[1].Target = o.Bindings[0].Target }, func(o *DockerOptions) { o.Bindings[1].Service = o.Bindings[0].Service }, func(o *DockerOptions) { o.Bindings[0].AdminOrigin = "http://example.com:5001" }, func(o *DockerOptions) { o.Bindings[0].AdminPort = 0 }} {
		opts, f := dockerFixture()
		change(&opts)
		if _, err := newOwnedDocker(context.Background(), opts, f.invoke); err == nil || len(f.calls) != 0 {
			t.Fatal("input preflight failed", err, f.calls)
		}
	}
}

func TestOwnedDockerDetectsDaemonOrOwnershipDrift(t *testing.T) {
	for _, kind := range []string{"daemon", "endpoint", "labels", "image", "missing"} {
		t.Run(kind, func(t *testing.T) {
			opts, f := dockerFixture()
			p, err := newOwnedDocker(context.Background(), opts, f.invoke)
			if err != nil {
				t.Fatal(err)
			}
			id := opts.Bindings[0].ContainerID
			s := f.states[id]
			switch kind {
			case "daemon":
				f.daemon = "replacement"
			case "endpoint":
				f.endpoint = "unix:///another.sock"
			case "labels":
				s.RunID = "replacement"
				f.states[id] = s
			case "image":
				s.ImageID = "sha256:" + strings.Repeat("e", 64)
				f.states[id] = s
			case "missing":
				delete(f.states, id)
			}
			if err := p.Stop(context.Background(), "replica-1"); err == nil {
				t.Fatal("drift accepted")
			}
			if f.mutations() != 0 {
				t.Fatal("foreign mutation")
			}
		})
	}
	for _, endpoint := range []string{"tcp://localhost:2375", "ssh://user@host", ""} {
		opts, f := dockerFixture()
		f.endpoint = endpoint
		if _, err := newOwnedDocker(context.Background(), opts, f.invoke); err == nil {
			t.Fatal("remote/invalid endpoint accepted")
		}
	}
}

func TestOwnedDockerDoesNotInventVerifiedReturn(t *testing.T) {
	for _, kind := range []string{"failed", "post-daemon", "post-label", "still-running", "port-change", "same-boot"} {
		t.Run(kind, func(t *testing.T) {
			opts, f := dockerFixture()
			p, err := newOwnedDocker(context.Background(), opts, f.invoke)
			if err != nil {
				t.Fatal(err)
			}
			id := opts.Bindings[0].ContainerID
			if kind == "port-change" || kind == "same-boot" {
				if err := p.Stop(context.Background(), "replica-1"); err != nil {
					t.Fatal(err)
				}
			}
			mutated := false
			f.hook = func(args []string) {
				if len(args) > 3 && args[2] == "container" && (args[3] == "stop" || args[3] == "start") {
					mutated = true
					return
				}
				if !mutated {
					return
				}
				s := f.states[id]
				switch kind {
				case "post-daemon":
					f.daemon = "other"
				case "post-label":
					s.RunID = "other"
				case "still-running":
					s.Running = true
					s.Status = "running"
				case "port-change":
					s.AdminBindings[0].HostPort = "6001"
				case "same-boot":
					s.StartedUTC = "2026-10-10T12:00:00Z"
				}
				f.states[id] = s
			}
			if kind == "failed" {
				p.invoke = func(ctx context.Context, args []string) ([]byte, error) {
					if args[2] == "container" && args[3] == "stop" {
						return nil, errors.New("daemon refused")
					}
					return f.invoke(ctx, args)
				}
			}
			if kind == "port-change" || kind == "same-boot" {
				err = p.Start(context.Background(), "replica-1")
			} else {
				err = p.Stop(context.Background(), "replica-1")
			}
			if err == nil {
				t.Fatal("unverified mutation claimed success")
			}
			if f.mutations() > 2 {
				t.Fatal("retry after failed mutation")
			}
		})
	}
}

func TestOwnedDockerCancellationOutputAndConcurrentTargets(t *testing.T) {
	opts, f := dockerFixture()
	p, err := newOwnedDocker(context.Background(), opts, f.invoke)
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := p.Stop(ctx, "replica-1"); !errors.Is(err, context.Canceled) || f.mutations() != 0 {
		t.Fatal(err)
	}
	if err := p.Stop(context.Background(), "missing"); !errors.Is(err, ErrDockerOwnership) {
		t.Fatal(err)
	}
	for _, data := range []string{strings.Repeat("x", (64<<10)+1), `{}`, `"daemon" {}`, `{"container_id":"a","container_id":"b"}`} {
		opts, _ := dockerFixture()
		if _, err := newOwnedDocker(context.Background(), opts, func(context.Context, []string) ([]byte, error) { return []byte(data), nil }); err == nil {
			t.Fatal("malformed/oversized output accepted")
		}
	}
	entered := make(chan string, 2)
	release := make(chan struct{})
	p.invoke = func(ctx context.Context, args []string) ([]byte, error) {
		if args[2] == "container" && args[3] == "stop" {
			entered <- args[len(args)-1]
			select {
			case <-release:
			case <-ctx.Done():
				return nil, ctx.Err()
			}
		}
		return f.invoke(ctx, args)
	}
	done := make(chan error, 2)
	go func() { done <- p.Stop(context.Background(), "replica-1") }()
	<-entered
	if err := p.Stop(context.Background(), "replica-1"); !errors.Is(err, ErrDockerBusy) {
		close(release)
		t.Fatal("concurrent same target not rejected", err)
	}
	go func() { done <- p.Stop(context.Background(), "replica-2") }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		close(release)
		t.Fatal("different targets serialized")
	}
	close(release)
	for range 2 {
		if err := <-done; err != nil {
			t.Fatal(err)
		}
	}
}

func TestDockerCommandHelper(t *testing.T) {
	switch os.Args[len(os.Args)-1] {
	case "ARR_TEST_STDOUT":
		fmt.Print(strings.Repeat("x", (64<<10)+1))
		os.Exit(0)
	case "ARR_TEST_STDERR":
		fmt.Fprint(os.Stderr, strings.Repeat("x", (16<<10)+1))
		os.Exit(0)
	case "ARR_TEST_SECRET":
		fmt.Fprint(os.Stderr, "ARR_SYNTHETIC_SECRET")
		os.Exit(1)
	case "ARR_TEST_SLEEP":
		time.Sleep(time.Minute)
		os.Exit(0)
	}
}

func TestDockerCommandBoundsNativeChildAndHidesStderr(t *testing.T) {
	path, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"ARR_TEST_STDOUT", "ARR_TEST_STDERR", "ARR_TEST_SECRET", "ARR_TEST_SLEEP"} {
		t.Run(mode, func(t *testing.T) {
			timeout := 5 * time.Second
			if mode == "ARR_TEST_SLEEP" {
				timeout = 100 * time.Millisecond
			}
			ctx, cancel := context.WithTimeout(context.Background(), timeout)
			defer cancel()
			_, err := executeDocker(ctx, path, []string{"-test.run=^TestDockerCommandHelper$", "--", mode})
			if err == nil || strings.Contains(err.Error(), "ARR_SYNTHETIC_SECRET") {
				t.Fatal("failed child exposed output or succeeded", err)
			}
			if mode == "ARR_TEST_STDOUT" || mode == "ARR_TEST_STDERR" {
				if !errors.Is(err, ErrDockerOutput) {
					t.Fatal("overflow not classified", err)
				}
			}
			if mode == "ARR_TEST_SLEEP" && !errors.Is(err, context.DeadlineExceeded) {
				t.Fatal("child not canceled", err)
			}
		})
	}
}

func TestOwnedDockerCopiesBindingsBeforeIOAndStrictlyDecodesInspection(t *testing.T) {
	opts, f := dockerFixture()
	f.hook = func([]string) { opts.Bindings[0].ContainerID = strings.Repeat("f", 64) }
	p, err := newOwnedDocker(context.Background(), opts, f.invoke)
	if err != nil {
		t.Fatal("caller rewrote binding while constructor performed IO", err)
	}
	if _, err := p.Snapshot(context.Background(), "replica-1"); err != nil {
		t.Fatal(err)
	}
	for _, kind := range []string{"missing", "duplicate", "null", "unknown", "port-case", "port-shadow", "invalid-utf8"} {
		t.Run(kind, func(t *testing.T) {
			opts, f := dockerFixture()
			_, err := newOwnedDocker(context.Background(), opts, func(ctx context.Context, args []string) ([]byte, error) {
				data, err := f.invoke(ctx, args)
				if err != nil || args[2] != "container" || args[3] != "inspect" {
					return data, err
				}
				text := string(data)
				switch kind {
				case "missing":
					text = strings.Replace(text, `"paused":false,`, "", 1)
				case "duplicate":
					text = strings.Replace(text, `"paused":false`, `"paused":false,"paused":false`, 1)
				case "null":
					text = strings.Replace(text, `"paused":false`, `"paused":null`, 1)
				case "unknown":
					text = strings.Replace(text, `"paused":false`, `"paused":false,"unexpected":"value"`, 1)
				case "port-case":
					text = strings.Replace(text, `"HostIp"`, `"Hostip"`, 1)
				case "port-shadow":
					text = strings.Replace(text, `"HostIp":"127.0.0.1"`, `"HostIp":"127.0.0.1","host_ip":"127.0.0.1"`, 1)
				case "invalid-utf8":
					return append(data, 0xff), nil
				}
				return []byte(text), nil
			})
			if !errors.Is(err, ErrDockerOutput) {
				t.Fatal("noncontract inspect accepted", err)
			}
		})
	}
}

func TestOwnedDockerRejectsUnownedReplicaReboot(t *testing.T) {
	opts, fake := dockerFixture()
	ctx := context.Background()
	owned, err := newOwnedDocker(ctx, opts, fake.invoke)
	if err != nil {
		t.Fatal(err)
	}
	id := opts.Bindings[0].ContainerID
	fake.mu.Lock()
	state := fake.states[id]
	state.StartedUTC = "2026-10-10T12:00:30Z"
	fake.states[id] = state
	fake.mu.Unlock()

	if _, err := owned.Snapshot(ctx, "replica-1"); !errors.Is(err, ErrDockerState) {
		t.Fatalf("unowned reboot accepted by snapshot: %v", err)
	}
	if err := owned.Stop(ctx, "replica-1"); !errors.Is(err, ErrDockerState) {
		t.Fatalf("unowned reboot accepted by stop: %v", err)
	}
	if fake.mutations() != 0 {
		t.Fatal("attempted mutation after discovering a foreign generation")
	}
	// Other replicas retain their independently bound generation.
	if _, err := owned.Snapshot(ctx, "replica-2"); err != nil {
		t.Fatal("unaffected replica rejected", err)
	}
}

func TestOwnedDockerRejectsUnexpectedRestartCount(t *testing.T) {
	opts, fake := dockerFixture()
	id := opts.Bindings[0].ContainerID
	fake.mu.Lock()
	state := fake.states[id]
	state.RestartCount = 1
	fake.states[id] = state
	fake.mu.Unlock()
	if _, err := newOwnedDocker(context.Background(), opts, fake.invoke); !errors.Is(err, ErrDockerState) {
		t.Fatalf("non-fresh container accepted at initialization: %v", err)
	}

	opts, fake = dockerFixture()
	owned, err := newOwnedDocker(context.Background(), opts, fake.invoke)
	if err != nil {
		t.Fatal(err)
	}
	id = opts.Bindings[0].ContainerID
	fake.mu.Lock()
	state = fake.states[id]
	state.RestartCount = 1
	fake.states[id] = state
	fake.mu.Unlock()
	if _, err := owned.Snapshot(context.Background(), "replica-1"); !errors.Is(err, ErrDockerState) {
		t.Fatalf("unexpected daemon restart count accepted: %v", err)
	}
	if fake.mutations() != 0 {
		t.Fatal("mutated container after unexpected restart history")
	}
}
