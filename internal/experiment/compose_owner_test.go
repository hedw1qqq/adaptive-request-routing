package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"
	"time"
)

func TestComposeOwnerInvalidBeforeDocker(t *testing.T) {
	c, o := deploymentFixture(t)
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	for _, bad := range []ComposeOwnerOptions{
		{Context: "unsafe context", RunID: "safe", Deployment: o, CommandTimeout: time.Second, Record: func(ComposeOwnership) error { return nil }},
		{Context: "default", RunID: "safe", Deployment: o, CommandTimeout: 0, Record: func(ComposeOwnership) error { return nil }},
		{Context: "default", RunID: "safe", Deployment: o, CommandTimeout: time.Second},
	} {
		calls := 0
		invoke := func(context.Context, []string) ([]byte, error) { calls++; return nil, errors.New("must not call") }
		if _, err := newComposeOwner(ctx, c, bad, invoke, invoke); err == nil || calls != 0 {
			t.Fatal("bad owner reached daemon", err, calls)
		}
	}
	good := ComposeOwnerOptions{Context: "default", RunID: "safe", Deployment: o, CommandTimeout: time.Second, Record: func(ComposeOwnership) error { return nil }}
	calls := 0
	invoke := func(context.Context, []string) ([]byte, error) { calls++; return nil, errors.New("must not call") }
	if _, err := newComposeOwner(context.Background(), c, good, invoke, invoke); err == nil || calls != 0 {
		t.Fatal("unbounded ownership accepted")
	}
}

type composeFake struct {
	daemon                   string
	states                   map[string]dockerInspection
	nets                     map[string]string
	project, run             string
	createCalls, removeCalls int
	createError              error
	partial                  bool
}

func TestComposeOwnerRejectsExternalGenerationBeforeCleanup(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	if err := p.Create(ctx); err != nil {
		t.Fatal(err)
	}
	if err := p.Start(ctx, "replica-4"); err != nil {
		t.Fatal(err)
	}
	id := p.containers["replica-4"]
	s := f.states[id]
	s.StartedUTC = "2026-10-12T00:00:02Z"
	f.states[id] = s
	if err := p.Cleanup(ctx); !errors.Is(err, ErrComposeOwnership) || f.removeCalls != 0 {
		t.Fatal("external restart accepted for cleanup", err, f.removeCalls)
	}
}

func TestComposeOwnerUsesVerifiedProcessGeneration(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	if err := p.Create(ctx); err != nil {
		t.Fatal(err)
	}
	if err := p.Start(ctx, "replica-4"); err != nil {
		t.Fatal(err)
	}
	id := p.containers["replica-4"]
	bound := &ownedDockerTarget{binding: DockerBinding{ContainerID: id}}
	bound.startedUTC.Store(f.states[id].StartedUTC)
	processes := &OwnedDocker{targets: map[string]*ownedDockerTarget{"replica-4": bound}}
	bound.startedUTC.Store("2026-10-12T00:00:01Z")
	if err := p.bindProcesses(processes); err == nil {
		t.Fatal("external initial generation adopted")
	}
	bound.startedUTC.Store(f.states[id].StartedUTC)
	if err := p.bindProcesses(processes); err != nil {
		t.Fatal(err)
	}
	s := f.states[id]
	s.StartedUTC = "2026-10-12T00:00:02Z"
	f.states[id] = s
	if _, err := p.inspectContainer(ctx, id); err == nil {
		t.Fatal("unregistered restart accepted")
	}
	// The actual OwnedDocker.Start transition is tested by the process suite;
	// the coordinator reads its adopted generation instead of a stale initial one.
	bound.startedUTC.Store(s.StartedUTC)
	if _, err := p.inspectContainer(ctx, id); err != nil {
		t.Fatal("verified scheduled start rejected", err)
	}
	if err := p.Cleanup(ctx); err != nil {
		t.Fatal(err)
	}
}

func composeOwnerModel(t *testing.T) (*ComposeOwner, *composeFake, context.Context) {
	t.Helper()
	c, o := deploymentFixture(t)
	if err := os.MkdirAll(filepath.Join(o.Directory, "input"), 0755); err != nil {
		t.Fatal(err)
	}
	d, err := BuildComposeDeployment(c, "owner_model", o)
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(c)
	for path, data := range map[string][]byte{"compose.json": d.JSON, "input/resolved-config.json": append(raw, '\n')} {
		if err := os.WriteFile(filepath.Join(o.Directory, path), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	f := &composeFake{daemon: "model-daemon", project: o.Project, run: "owner_model", states: map[string]dockerInspection{}, nets: map[string]string{}}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	t.Cleanup(cancel)
	var owner *ComposeOwner
	opts := ComposeOwnerOptions{Context: "test-local", RunID: f.run, Deployment: o, CommandTimeout: time.Second, Record: func(row ComposeOwnership) error {
		delete(row.ContainerIDs, "router") // callback cannot mutate the owned ledger.
		if owner != nil {
			if _, err := owner.ContainerID("router"); !errors.Is(err, ErrDockerBusy) {
				return errors.New("callback reentered owner")
			}
		}
		return nil
	}}
	owner, err = newComposeOwner(ctx, c, opts, f.invoke, func(ctx context.Context, args []string) ([]byte, error) {
		f.createCalls++
		names := []string{"router", "replica-1", "replica-2", "replica-3", "replica-4", "generator", "clock-relay", "prometheus", "grafana"}
		if f.partial {
			names = names[:1]
		}
		for i, name := range names {
			image := o.AppImage
			role := name
			if strings.HasPrefix(name, "replica-") {
				role = "replica"
			}
			switch name {
			case "generator":
				image = "sha256:" + strings.Repeat("2", 64)
			case "prometheus":
				image = "sha256:" + strings.Repeat("3", 64)
			case "grafana":
				image = "sha256:" + strings.Repeat("4", 64)
			}
			id := fmt.Sprintf("%064x", i+1)
			f.states[id] = dockerInspection{ID: id, Project: f.project, Service: name, RunID: f.run, Role: role, Oneoff: "False", Status: "created", RestartPolicy: "no", ImageID: image, StartedUTC: "0001-01-01T00:00:00Z", FinishedUTC: "0001-01-01T00:00:00Z"}
		}
		for i, kind := range []string{"data", "clock", "control"} {
			f.nets[kind] = fmt.Sprintf("%064x", 100+i)
		}
		return nil, f.createError
	})
	if err != nil {
		t.Fatal(err)
	}
	return owner, f, ctx
}

func (f *composeFake) invoke(ctx context.Context, args []string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if len(args) < 3 || args[0] != "--context" || args[1] != "test-local" {
		return nil, errors.New("foreign context")
	}
	a := args[2:]
	switch a[0] {
	case "context":
		return json.Marshal("unix:///model")
	case "info":
		return json.Marshal(f.daemon)
	case "image":
		for _, arg := range a {
			if arg == "--platform" {
				return nil, errors.New("platform child ID must not replace Container.Image index ID")
			}
		}
		image := a[len(a)-1]
		if at := strings.LastIndex(image, "@"); at >= 0 {
			image = image[at+1:]
		}
		return json.Marshal(image)
	case "ps":
		ids := []string{}
		for id := range f.states {
			ids = append(ids, id)
		}
		sort.Strings(ids)
		return []byte(strings.Join(ids, "\n")), nil
	case "container":
		id := a[len(a)-1]
		s, ok := f.states[id]
		if !ok {
			return nil, ErrDockerState
		}
		switch a[1] {
		case "inspect":
			return json.Marshal(s)
		case "start":
			s.Running = true
			s.Status = "running"
			s.StartedUTC = "2026-10-12T00:00:00Z"
			f.states[id] = s
		case "stop":
			s.Running = false
			s.Status = "exited"
			s.FinishedUTC = "2026-10-12T00:00:01Z"
			f.states[id] = s
		case "rm":
			if s.Running {
				return nil, ErrDockerState
			}
			delete(f.states, id)
			f.removeCalls++
		default:
			return nil, errors.New("unexpected container operation")
		}
		return []byte(id + "\n"), nil
	case "network":
		if a[1] == "ls" {
			ids := []string{}
			for _, id := range f.nets {
				ids = append(ids, id)
			}
			return []byte(strings.Join(ids, "\n")), nil
		}
		key := a[len(a)-1]
		kind := ""
		for k, id := range f.nets {
			if key == id || key == f.project+"-"+k {
				kind = k
			}
		}
		if kind == "" {
			return nil, ErrDockerState
		}
		switch a[1] {
		case "inspect":
			return json.Marshal(map[string]any{"ID": f.nets[kind], "Name": f.project + "-" + kind, "Labels": map[string]string{"com.docker.compose.project": f.project, "io.arr.run-id": f.run}, "Internal": kind == "clock", "Containers": map[string]any{}})
		case "rm":
			id := f.nets[kind]
			delete(f.nets, kind)
			return []byte(id + "\n"), nil
		}
	}
	return nil, errors.New("unexpected docker operation")
}

func TestComposeOwnerCreateStartAndCleanupModel(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	if err := p.Create(ctx); err != nil {
		t.Fatal(err)
	}
	if err := p.Create(ctx); err == nil || f.createCalls != 1 {
		t.Fatal("dispatch repeated", err)
	}
	if err := p.Start(ctx, "generator"); err == nil {
		t.Fatal("generator started outside producer")
	}
	if err := p.Start(ctx, "router"); err != nil {
		t.Fatal(err)
	}
	if id, err := p.ContainerID("router"); err != nil || id == "" {
		t.Fatal("ledger mutated by callback", err)
	}
	if err := p.Cleanup(ctx); err != nil {
		t.Fatal(err)
	}
	if len(f.states) != 0 || len(f.nets) != 0 || f.removeCalls != 9 {
		t.Fatal("owned resources remain")
	}
}

func TestComposeOwnerForeignOrDaemonChangePreventsCleanupMutation(t *testing.T) {
	for _, kind := range []string{"foreign", "daemon"} {
		t.Run(kind, func(t *testing.T) {
			p, f, ctx := composeOwnerModel(t)
			if err := p.Create(ctx); err != nil {
				t.Fatal(err)
			}
			if kind == "daemon" {
				f.daemon = "other-daemon"
			} else {
				f.states[strings.Repeat("f", 64)] = dockerInspection{ID: strings.Repeat("f", 64), Project: f.project, RunID: f.run, Service: "evil", Role: "evil"}
			}
			if err := p.Cleanup(ctx); err == nil || f.removeCalls != 0 {
				t.Fatal("foreign cleanup mutated", err, f.removeCalls)
			}
		})
	}
}

func TestComposeOwnerCanceledDispatchCannotCertifyCleanup(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	f.partial = true
	f.createError = context.Canceled
	if err := p.Create(ctx); err == nil {
		t.Fatal("uncertain creation certified")
	}
	if err := p.Cleanup(ctx); err == nil {
		t.Fatal("uncertain in-flight dispatch certified by current absence")
	}
}

func TestComposeOwnerBusyDoesNotBlockCallbackOrSecondOperation(t *testing.T) {
	p, _, ctx := composeOwnerModel(t)
	original := p.compose
	entered, release := make(chan struct{}), make(chan struct{})
	p.compose = func(ctx context.Context, args []string) ([]byte, error) {
		close(entered)
		<-release
		return original(ctx, args)
	}
	done := make(chan error, 1)
	go func() { done <- p.Create(ctx) }()
	select {
	case <-entered:
	case <-ctx.Done():
		t.Fatal("create did not enter")
	}
	if err := p.Start(ctx, "router"); !errors.Is(err, ErrDockerBusy) {
		t.Error("second operation blocked or accepted", err)
	}
	close(release)
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if err := p.Cleanup(ctx); err != nil {
		t.Fatal(err)
	}
}

func TestComposeOwnerRecordFailurePreventsDispatch(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	p.opts.Record = func(ComposeOwnership) error { return errors.New("record IO failed") }
	if err := p.Create(ctx); err == nil || f.createCalls != 0 {
		t.Fatal("unrecorded intent dispatched", err, f.createCalls)
	}
}

func TestComposeOwnerPartialCreateCanRemoveKnownResources(t *testing.T) {
	p, f, ctx := composeOwnerModel(t)
	f.partial = true
	f.createError = ErrDockerCommand
	if err := p.Create(ctx); err == nil {
		t.Fatal("partial create accepted")
	}
	if err := p.Create(ctx); err == nil || f.createCalls != 1 {
		t.Fatal("partial creation replayed")
	}
	if err := p.Cleanup(ctx); err != nil {
		t.Fatal(err)
	}
	if len(f.states) != 0 || len(f.nets) != 0 {
		t.Fatal("partial resources remain")
	}
	if err := p.Cleanup(ctx); err != nil {
		t.Fatal("cleanup not idempotent", err)
	}
}
