package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// DockerProducerOptions adopts one fresh container. Creation, source/config
// provenance, resource budgets and deletion belong to the caller. Recorders must
// bound their IO and outlive Wait/Close. No container clock binding is implied.
type DockerProducerOptions struct {
	Context, Project, RunID, ContainerID, ImageID string
	CommandTimeout                                time.Duration
	MaxStdoutBytes                                int64
	Stdout, Stderr                                io.Writer
	Record                                        func(ProducerRecord) error
	RecordState                                   func(DockerGeneratorSnapshot) error
	// Empty preserves the stock producer. Source/mount provenance is the creator's responsibility.
	ClockSource string
}

type dockerGeneratorInspection struct {
	Container       dockerInspection `json:"container"`
	TTY             bool             `json:"tty"`
	AutoRemove      bool             `json:"auto_remove"`
	Path            string           `json:"path"`
	Args            []string         `json:"args"`
	LogDriver       string           `json:"log_driver"`
	LogOptionsEmpty bool             `json:"log_options_empty"`
}

func (dockerGeneratorInspection) RequiredKeys() []string {
	return []string{"container", "tty", "auto_remove", "path", "args", "log_driver", "log_options_empty"}
}

// DockerGeneratorSnapshot is diagnostic process evidence, not measurement time.
type DockerGeneratorSnapshot struct {
	Inspection  dockerGeneratorInspection `json:"inspection"`
	Context     string                    `json:"context"`
	DaemonID    string                    `json:"daemon_id"`
	ObservedUTC string                    `json:"observed_utc"`
}

type dockerFollow func(context.Context, []string, io.Writer, io.Writer) error

// DockerProducer owns both its read CLI and the bound container generation.
// A canceled CLI alone never establishes that a generator has stopped.
type DockerProducer struct {
	owner      *OwnedDocker
	opts       DockerProducerOptions
	generation string // constructor/owner goroutine only
	stream     *producerStream
	cancel     context.CancelFunc
	done       chan struct{}
	result     error // immutable after done closes
}

func generatorArgs() []string {
	return []string{"run", "--config", "/data/k6-config.json", "--quiet", "--no-usage-report", "--new-machine-readable-summary=false", "--log-format=json", "--log-output=stdout", "/work/load/workload.mjs"}
}
func monotonicGeneratorArgs() []string {
	args := generatorArgs()
	args[len(args)-1] = "/work/load/monotonic-bound-workload.mjs"
	return args
}

func StartDockerProducer(ctx context.Context, o DockerProducerOptions) (*DockerProducer, error) {
	path, err := exec.LookPath("docker")
	if err != nil {
		return nil, ErrDockerCommand
	}
	path, err = filepath.Abs(path)
	if err != nil {
		return nil, ErrDockerCommand
	}
	return newDockerProducer(ctx, o,
		func(c context.Context, a []string) ([]byte, error) { return executeDocker(c, path, a) },
		func(c context.Context, a []string, out, stderr io.Writer) error {
			cmd := exec.CommandContext(c, path, a...)
			cmd.Stdout, cmd.Stderr, cmd.WaitDelay = out, stderr, time.Second
			return cmd.Run()
		})
}

func newDockerProducer(parent context.Context, o DockerProducerOptions, invoke dockerInvoke, follow dockerFollow) (*DockerProducer, error) {
	if o.ClockSource != "" && o.ClockSource != monotonicProducerSource {
		return nil, ErrProducerStart
	}
	_, deadline := parent.Deadline()
	if !deadline || parent.Err() != nil || !dockerContextName.MatchString(o.Context) || !dockerProjectName.MatchString(o.Project) || !validControlID(o.RunID) || !dockerFullID.MatchString(o.ContainerID) || !dockerImageID.MatchString(o.ImageID) || o.CommandTimeout <= 0 || o.CommandTimeout > 5*time.Second || o.MaxStdoutBytes <= 0 || o.MaxStdoutBytes > 1<<40 || o.Stdout == nil || o.Stderr == nil || o.Record == nil || o.RecordState == nil || invoke == nil || follow == nil {
		return nil, ErrProducerStart
	}
	owner := &OwnedDocker{context: o.Context, project: o.Project, runID: o.RunID, timeout: o.CommandTimeout, invoke: invoke}
	endpoint, daemon, err := owner.fingerprint(parent)
	if err != nil {
		return nil, err
	}
	if !localDockerEndpoint(endpoint) {
		return nil, ErrDockerOwnership
	}
	owner.endpoint, owner.daemonID = endpoint, daemon
	p := &DockerProducer{owner: owner, opts: o, done: make(chan struct{})}
	s, err := p.snapshot(parent)
	if err != nil {
		return nil, err
	}
	if s.Inspection.Container.Status != "created" {
		return nil, ErrDockerState
	}
	if err = o.RecordState(s); err != nil {
		return nil, err
	}
	// Recorders may take time. Revalidate immediately before the sole dispatch.
	s, err = p.snapshot(parent)
	if err != nil {
		return nil, err
	}
	if s.Inspection.Container.Status != "created" {
		return nil, ErrDockerState
	}
	reply, err := owner.command(parent, "container", "start", o.ContainerID)
	if err == nil && strings.TrimSpace(string(reply)) != o.ContainerID {
		err = ErrDockerOutput
	}
	if err == nil {
		s, err = p.snapshot(parent)
		if err == nil && s.Inspection.Container.Status == "created" {
			err = ErrDockerState
		}
		if err == nil {
			p.generation = s.Inspection.Container.StartedUTC
			err = o.RecordState(s)
		}
	}
	if err != nil {
		return nil, errors.Join(err, p.cleanup())
	}
	ctx, cancel := context.WithCancel(parent)
	p.cancel = cancel
	p.stream = newProducerStream(o.RunID, o.MaxStdoutBytes, o.Stdout, o.Record, cancel)
	if o.ClockSource == monotonicProducerSource {
		p.stream = newMonotonicProducerStream(o.RunID, o.MaxStdoutBytes, o.Stdout, o.Record, cancel)
	}
	stderr := &producerStderr{raw: o.Stderr, cancel: cancel}
	go func() {
		err := follow(ctx, []string{"--context", o.Context, "container", "logs", "--follow", o.ContainerID}, p.stream, stderr)
		if err == nil {
			err = p.stream.finish()
		}
		// follow has joined its CLI and both writers before reading parser state.
		err = errors.Join(err, p.stream.err, stderr.err, ctx.Err())
		if err == nil {
			check, stop := context.WithTimeout(context.Background(), 30*time.Second)
			s, stateErr := p.snapshot(check)
			stop()
			if stateErr == nil && (s.Inspection.Container.Status != "exited" || s.Inspection.Container.ExitCode != 0) {
				stateErr = ErrDockerState
			}
			if stateErr == nil {
				stateErr = o.RecordState(s)
			}
			err = stateErr
		}
		cancel()
		if err != nil {
			err = errors.Join(err, p.cleanup())
		}
		p.result = err
		close(p.done)
	}()
	return p, nil
}

func (p *DockerProducer) snapshot(ctx context.Context) (DockerGeneratorSnapshot, error) {
	if err := p.owner.verifyDaemon(ctx); err != nil {
		return DockerGeneratorSnapshot{}, err
	}
	format := `{"container":` + inspectionFormat(0) + `,"tty":{{json .Config.Tty}},"auto_remove":{{json .HostConfig.AutoRemove}},"path":{{json .Path}},"args":{{json .Args}},"log_driver":{{json .HostConfig.LogConfig.Type}},"log_options_empty":{{eq (len .HostConfig.LogConfig.Config) 0}}}`
	data, err := p.owner.command(ctx, "container", "inspect", "--format", format, p.opts.ContainerID)
	if err != nil {
		return DockerGeneratorSnapshot{}, err
	}
	var s dockerGeneratorInspection
	var raw struct {
		Container json.RawMessage `json:"container"`
	}
	if contracts.DecodeStrict(data, &s) != nil || json.Unmarshal(data, &raw) != nil || contracts.DecodeStrict(raw.Container, &s.Container) != nil {
		return DockerGeneratorSnapshot{}, ErrDockerOutput
	}
	c := s.Container
	expectedPath, expectedArgs := "k6", generatorArgs()
	if p.opts.ClockSource == monotonicProducerSource {
		expectedPath, expectedArgs = "/arr-k6", monotonicGeneratorArgs()
	}
	if c.ID != p.opts.ContainerID || c.Project != p.opts.Project || c.RunID != p.opts.RunID || c.ImageID != p.opts.ImageID || c.Service != "generator" || c.Role != "generator" || strings.ToLower(c.Oneoff) != "false" || c.RestartPolicy != "no" || s.TTY || s.AutoRemove || s.Path != expectedPath || !slices.Equal(s.Args, expectedArgs) || s.LogDriver != "json-file" || !s.LogOptionsEmpty {
		return DockerGeneratorSnapshot{}, ErrDockerOwnership
	}
	if c.Paused || c.Restarting || c.RestartCount != 0 || !validUTC(c.StartedUTC) || !validUTC(c.FinishedUTC) || c.Running != (c.Status == "running") {
		return DockerGeneratorSnapshot{}, ErrDockerState
	}
	start, _ := time.Parse(time.RFC3339Nano, c.StartedUTC)
	finish, _ := time.Parse(time.RFC3339Nano, c.FinishedUTC)
	switch c.Status {
	case "created":
		if !start.IsZero() || !finish.IsZero() || c.ExitCode != 0 {
			return DockerGeneratorSnapshot{}, ErrDockerState
		}
	case "running":
		if start.IsZero() || !finish.IsZero() {
			return DockerGeneratorSnapshot{}, ErrDockerState
		}
	case "exited":
		if start.IsZero() || finish.IsZero() || finish.Before(start) {
			return DockerGeneratorSnapshot{}, ErrDockerState
		}
	default:
		return DockerGeneratorSnapshot{}, ErrDockerState
	}
	if p.generation != "" && c.StartedUTC != p.generation {
		return DockerGeneratorSnapshot{}, ErrDockerState
	}
	return DockerGeneratorSnapshot{s, p.opts.Context, p.owner.daemonID, time.Now().UTC().Format(time.RFC3339Nano)}, nil
}

// Independent deadline: a canceled parent cannot prevent owned cleanup. A
// mismatch leaves cleanup unknown and forbids mutation of an unbound process.
func (p *DockerProducer) cleanup() error {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	s, err := p.snapshot(ctx)
	if err != nil {
		return err
	}
	if s.Inspection.Container.Status == "running" {
		if p.generation == "" {
			p.generation = s.Inspection.Container.StartedUTC
		}
		reply, dispatchErr := p.owner.command(ctx, "container", "stop", "--timeout", "0", p.opts.ContainerID)
		if dispatchErr == nil && strings.TrimSpace(string(reply)) != p.opts.ContainerID {
			dispatchErr = ErrDockerOutput
		}
		after, checkErr := p.snapshot(ctx)
		if checkErr == nil && after.Inspection.Container.Status != "exited" {
			checkErr = ErrDockerState
		}
		if checkErr == nil {
			checkErr = p.opts.RecordState(after)
		}
		return errors.Join(dispatchErr, checkErr)
	}
	return p.opts.RecordState(s)
}

func (p *DockerProducer) completedError() error {
	select {
	case <-p.done:
		return p.result
	default:
		return nil
	}
}
func (p *DockerProducer) AwaitAnchor(ctx context.Context) (ProducerObservation, error) {
	if p.opts.ClockSource != "" {
		return ProducerObservation{}, ErrProducerOutput
	}
	return awaitProducerSource(ctx, p.done, p.stream.anchor, p.completedError)
}
func (p *DockerProducer) AwaitMonotonicAnchor(ctx context.Context) (MonotonicProducerObservation, error) {
	if p.opts.ClockSource != monotonicProducerSource || p.stream.monotonicAnchor == nil {
		return MonotonicProducerObservation{}, ErrProducerOutput
	}
	return awaitProducerSource(ctx, p.done, p.stream.monotonicAnchor, p.completedError)
}
func (p *DockerProducer) Wait(ctx context.Context) error {
	select {
	case <-p.done:
		return p.result
	default:
	}
	select {
	case <-p.done:
		return p.result
	case <-ctx.Done():
		return ctx.Err()
	}
}
func (p *DockerProducer) Close() error {
	select {
	case <-p.done:
		return p.result
	default:
	}
	p.cancel()
	<-p.done
	return p.result
}
