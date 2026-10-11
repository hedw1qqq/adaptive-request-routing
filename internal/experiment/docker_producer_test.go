package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"sync"
	"testing"
	"time"
)

type fakeGenerator struct {
	mu            sync.Mutex
	state         dockerGeneratorInspection
	starts, stops int
}

func generatorFixture() (DockerProducerOptions, *fakeGenerator) {
	id := strings.Repeat("a", 64)
	image := "sha256:" + strings.Repeat("b", 64)
	o := DockerProducerOptions{Context: "test-local", Project: "arr-functional-0123456789ab", RunID: streamRun, ContainerID: id, ImageID: image, CommandTimeout: time.Second, MaxStdoutBytes: 1 << 20, Stdout: io.Discard, Stderr: io.Discard, Record: func(ProducerRecord) error { return nil }, RecordState: func(DockerGeneratorSnapshot) error { return nil }}
	f := &fakeGenerator{state: dockerGeneratorInspection{Container: dockerInspection{ID: id, Project: o.Project, Service: "generator", RunID: streamRun, Role: "generator", Oneoff: "False", Status: "created", RestartPolicy: "no", ImageID: image, StartedUTC: "0001-01-01T00:00:00Z", FinishedUTC: "0001-01-01T00:00:00Z"}, Path: "k6", Args: []string{"run", "--config", "/data/k6-config.json", "--quiet", "--no-usage-report", "--new-machine-readable-summary=false", "--log-format=json", "--log-output=stdout", "/work/load/workload.mjs"}, LogDriver: "json-file", LogOptionsEmpty: true}}
	return o, f
}
func (f *fakeGenerator) invoke(ctx context.Context, args []string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if len(args) < 3 || args[0] != "--context" || args[1] != "test-local" {
		return nil, ErrDockerOwnership
	}
	a := args[2:]
	if a[0] == "context" {
		return json.Marshal("unix:///var/run/docker.sock")
	}
	if a[0] == "info" {
		return json.Marshal("test-daemon")
	}
	if a[0] != "container" || a[len(a)-1] != f.state.Container.ID {
		return nil, ErrDockerOwnership
	}
	switch a[1] {
	case "inspect":
		return json.Marshal(f.state)
	case "start":
		f.starts++
		f.state.Container.Status = "running"
		f.state.Container.Running = true
		f.state.Container.StartedUTC = "2026-10-11T12:00:00Z"
	case "stop":
		f.stops++
		f.state.Container.Status = "exited"
		f.state.Container.Running = false
		f.state.Container.ExitCode = 137
		f.state.Container.FinishedUTC = "2026-10-11T12:00:01Z"
	default:
		return nil, ErrDockerCommand
	}
	return []byte(f.state.Container.ID + "\n"), nil
}
func (f *fakeGenerator) complete() {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.state.Container.Status = "exited"
	f.state.Container.Running = false
	f.state.Container.ExitCode = 0
	f.state.Container.FinishedUTC = "2026-10-11T12:00:01Z"
}
func (f *fakeGenerator) counts() (int, int, bool) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.starts, f.stops, f.state.Container.Running
}
func generatorContext(t *testing.T) context.Context {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	t.Cleanup(cancel)
	return ctx
}

func TestDockerProducerChecksFreshIdentityBeforeStart(t *testing.T) {
	for _, mode := range []string{"foreign", "image", "running", "used", "tty", "autoremove", "rotation", "command", "role", "missing-recorder"} {
		t.Run(mode, func(t *testing.T) {
			o, f := generatorFixture()
			switch mode {
			case "foreign":
				f.state.Container.Project = "arr-functional-ffffffffffff"
			case "image":
				f.state.Container.ImageID = "sha256:" + strings.Repeat("c", 64)
			case "running":
				f.state.Container.Running = true
				f.state.Container.Status = "running"
			case "used":
				f.state.Container.StartedUTC = "2026-10-11T12:00:00Z"
			case "tty":
				f.state.TTY = true
			case "autoremove":
				f.state.AutoRemove = true
			case "rotation":
				f.state.LogOptionsEmpty = false
			case "command":
				f.state.Args[0] = "cloud"
			case "role":
				f.state.Container.Role = "replica"
			case "missing-recorder":
				o.RecordState = nil
			}
			_, err := newDockerProducer(generatorContext(t), o, f.invoke, func(context.Context, []string, io.Writer, io.Writer) error { t.Error("reader launched"); return nil })
			starts, stops, _ := f.counts()
			if err == nil || starts != 0 || stops != 0 {
				t.Fatal("invalid target mutated", err, starts, stops)
			}
		})
	}
}

func TestDockerProducerCompletesAndKeepsLogs(t *testing.T) {
	o, f := generatorFixture()
	var raw bytes.Buffer
	var records []string
	var states []string
	o.Stdout = &raw
	o.Record = func(r ProducerRecord) error { records = append(records, r.Kind); return nil }
	o.RecordState = func(s DockerGeneratorSnapshot) error {
		states = append(states, s.Inspection.Container.Status)
		return nil
	}
	p, err := newDockerProducer(generatorContext(t), o, f.invoke, func(ctx context.Context, args []string, out, stderr io.Writer) error {
		if strings.Join(args, " ") != "--context test-local container logs --follow "+o.ContainerID {
			t.Error("wrong read command", args)
		}
		_, err := io.WriteString(out, streamLog(streamAnchor())+streamSummary(0)+"\n")
		f.complete()
		return err
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := p.Wait(context.Background()); err != nil {
		t.Fatal(err)
	}
	if _, err := p.AwaitAnchor(context.Background()); err != nil {
		t.Fatal(err)
	}
	starts, stops, running := f.counts()
	if starts != 1 || stops != 0 || running || strings.Join(records, ",") != "anchor,summary" || strings.Join(states, ",") != "created,running,exited" || raw.Len() == 0 {
		t.Fatal(starts, stops, running, records, states)
	}
}

func TestDockerProducerCancellationStopsContainerAndJoins(t *testing.T) {
	o, f := generatorFixture()
	p, err := newDockerProducer(generatorContext(t), o, f.invoke, func(ctx context.Context, _ []string, out, stderr io.Writer) error {
		_, err := io.WriteString(out, streamLog(streamAnchor()))
		if err != nil {
			return err
		}
		<-ctx.Done()
		return ctx.Err()
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := p.AwaitAnchor(context.Background()); err != nil {
		t.Fatal(err)
	}
	observe, cancel := context.WithTimeout(context.Background(), time.Millisecond)
	defer cancel()
	if err := p.Wait(observe); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatal("observer canceled owner", err)
	}
	_, _, running := f.counts()
	if !running {
		t.Fatal("observer stopped generator")
	}
	if err := p.Close(); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	starts, stops, running := f.counts()
	if starts != 1 || stops != 1 || running {
		t.Fatal("container/reader leaked", starts, stops, running)
	}
	if _, err := p.AwaitAnchor(context.Background()); err == nil {
		t.Fatal("failed producer offered source")
	}
}

func TestDockerProducerRecorderFailuresPreventOrStopLoad(t *testing.T) {
	for _, late := range []bool{false, true} {
		t.Run(map[bool]string{false: "initial", true: "started"}[late], func(t *testing.T) {
			o, f := generatorFixture()
			want := errors.New("synthetic recorder failure")
			o.RecordState = func(s DockerGeneratorSnapshot) error {
				if !late || s.Inspection.Container.Status == "running" {
					return want
				}
				return nil
			}
			_, err := newDockerProducer(generatorContext(t), o, f.invoke, func(context.Context, []string, io.Writer, io.Writer) error {
				t.Error("reader should not launch")
				return nil
			})
			starts, stops, running := f.counts()
			expected := 0
			if late {
				expected = 1
			}
			if !errors.Is(err, want) || starts != expected || stops != expected || running {
				t.Fatal(err, starts, stops, running)
			}
		})
	}
}

func TestDockerProducerGenerationChangePreventsCleanupMutation(t *testing.T) {
	o, f := generatorFixture()
	p, err := newDockerProducer(generatorContext(t), o, f.invoke, func(ctx context.Context, _ []string, out, stderr io.Writer) error {
		_, err := io.WriteString(out, streamLog(streamAnchor()))
		if err != nil {
			return err
		}
		<-ctx.Done()
		return ctx.Err()
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := p.AwaitAnchor(context.Background()); err != nil {
		t.Fatal(err)
	}
	f.mu.Lock()
	f.state.Container.StartedUTC = "2026-10-11T12:00:30Z"
	f.mu.Unlock()
	if err := p.Close(); !errors.Is(err, ErrDockerState) {
		t.Fatal("unowned generation accepted", err)
	}
	_, stops, running := f.counts()
	if stops != 0 || !running {
		t.Fatal("unknown generation mutated", stops, running)
	}
}

func TestDockerProducerFailedStreamsAndExitNeverSucceed(t *testing.T) {
	for _, mode := range []string{"missing-summary", "bad-json", "budget", "record", "storage", "stderr", "nonzero", "premature-eof", "parent-cancel"} {
		t.Run(mode, func(t *testing.T) {
			o, f := generatorFixture()
			ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
			defer cancel()
			want := errors.New("synthetic record error")
			if mode == "storage" {
				o.Stdout = producerFailedWriter{want}
			}
			if mode == "record" {
				o.Record = func(ProducerRecord) error { return want }
			}
			if mode == "budget" {
				o.MaxStdoutBytes = 1
			}
			p, err := newDockerProducer(ctx, o, f.invoke, func(c context.Context, _ []string, out, stderr io.Writer) error {
				if mode == "bad-json" {
					_, e := io.WriteString(out, "ARR_ANCHOR {}\n")
					return e
				}
				if mode == "stderr" {
					_, e := io.WriteString(stderr, strings.Repeat("x", (16<<10)+1))
					return e
				}
				_, e := io.WriteString(out, streamLog(streamAnchor()))
				if e != nil {
					return e
				}
				if mode == "parent-cancel" {
					cancel()
					<-c.Done()
					return c.Err()
				}
				if mode == "missing-summary" {
					return nil
				}
				_, e = io.WriteString(out, streamSummary(0)+"\n")
				if mode == "nonzero" {
					f.complete()
					f.mu.Lock()
					f.state.Container.ExitCode = 1
					f.mu.Unlock()
				}
				return e
			})
			if err != nil {
				t.Fatal(err)
			}
			err = p.Wait(context.Background())
			starts, stops, running := f.counts()
			expectedStops := 1
			if mode == "nonzero" {
				expectedStops = 0
			}
			if err == nil || starts != 1 || stops != expectedStops || running {
				t.Fatal(mode, err, starts, stops, running)
			}
			if (mode == "record" || mode == "storage") && !errors.Is(err, want) {
				t.Fatal(err)
			}
		})
	}
}

func TestDockerProducerStopReplyDoesNotProveExited(t *testing.T) {
	o, f := generatorFixture()
	invoke := func(ctx context.Context, args []string) ([]byte, error) {
		if len(args) > 3 && args[2] == "container" && args[3] == "stop" {
			return []byte(o.ContainerID + "\n"), nil
		}
		return f.invoke(ctx, args)
	}
	p, err := newDockerProducer(generatorContext(t), o, invoke, func(ctx context.Context, _ []string, out, stderr io.Writer) error {
		_, err := io.WriteString(out, streamLog(streamAnchor()))
		if err != nil {
			return err
		}
		<-ctx.Done()
		return ctx.Err()
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = p.AwaitAnchor(context.Background()); err != nil {
		t.Fatal(err)
	}
	if err = p.Close(); !errors.Is(err, ErrDockerState) {
		t.Fatal("stop reply mistaken for exit proof", err)
	}
	_, _, running := f.counts()
	if !running {
		t.Fatal("fixture should retain unknown running generator")
	}
}

func TestDockerProducerUncertainStartIsInspectedAndStopped(t *testing.T) {
	for _, badReply := range []bool{false, true} {
		t.Run(map[bool]string{false: "dispatch-error", true: "bad-reply"}[badReply], func(t *testing.T) {
			o, f := generatorFixture()
			invoke := func(ctx context.Context, args []string) ([]byte, error) {
				data, err := f.invoke(ctx, args)
				if len(args) > 3 && args[2] == "container" && args[3] == "start" {
					if badReply {
						return []byte("other-container\n"), nil
					}
					return nil, ErrDockerCommand
				}
				return data, err
			}
			_, err := newDockerProducer(generatorContext(t), o, invoke, func(context.Context, []string, io.Writer, io.Writer) error {
				t.Error("reader launched after uncertain dispatch")
				return nil
			})
			starts, stops, running := f.counts()
			if err == nil || starts != 1 || stops != 1 || running {
				t.Fatal(err, starts, stops, running)
			}
		})
	}
}

func TestDockerProducerDaemonChangeForbidsStop(t *testing.T) {
	o, f := generatorFixture()
	var mu sync.Mutex
	changed := false
	invoke := func(ctx context.Context, args []string) ([]byte, error) {
		mu.Lock()
		swap := changed
		mu.Unlock()
		if swap && len(args) > 2 && args[2] == "info" {
			return json.Marshal("another-daemon")
		}
		return f.invoke(ctx, args)
	}
	p, err := newDockerProducer(generatorContext(t), o, invoke, func(ctx context.Context, _ []string, out, stderr io.Writer) error {
		_, e := io.WriteString(out, streamLog(streamAnchor()))
		if e != nil {
			return e
		}
		<-ctx.Done()
		return ctx.Err()
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = p.AwaitAnchor(context.Background()); err != nil {
		t.Fatal(err)
	}
	mu.Lock()
	changed = true
	mu.Unlock()
	if err = p.Close(); !errors.Is(err, ErrDockerOwnership) {
		t.Fatal(err)
	}
	_, stops, running := f.counts()
	if stops != 0 || !running {
		t.Fatal("foreign daemon mutated", stops, running)
	}
}

func TestDockerProducerMissingOrNullInspectionIsNotFresh(t *testing.T) {
	for _, nested := range []bool{false, true} {
		for _, null := range []bool{false, true} {
			o, f := generatorFixture()
			invoke := func(ctx context.Context, args []string) ([]byte, error) {
				data, err := f.invoke(ctx, args)
				if len(args) > 3 && args[2] == "container" && args[3] == "inspect" {
					var m map[string]any
					_ = json.Unmarshal(data, &m)
					field := "tty"
					object := m
					if nested {
						object = m["container"].(map[string]any)
						field = "running"
					}
					if null {
						object[field] = nil
					} else {
						delete(object, field)
					}
					return json.Marshal(m)
				}
				return data, err
			}
			_, err := newDockerProducer(generatorContext(t), o, invoke, func(context.Context, []string, io.Writer, io.Writer) error {
				t.Error("invalid inspect launched reader")
				return nil
			})
			starts, stops, _ := f.counts()
			if !errors.Is(err, ErrDockerOutput) || starts != 0 || stops != 0 {
				t.Fatal(err, starts, stops)
			}
		}
	}
}
