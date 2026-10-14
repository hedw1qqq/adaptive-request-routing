package experiment

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"net/url"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

var (
	ErrDockerOwnership = errors.New("docker: ownership or daemon binding mismatch")
	ErrDockerState     = errors.New("docker: unexpected process state")
	ErrDockerBusy      = errors.New("docker: target operation already active")
	ErrDockerCommand   = errors.New("docker: command failed")
	ErrDockerOutput    = errors.New("docker: malformed or oversized output")
)

const maxDockerStdout = 64 << 10
const maxDockerStderr = 16 << 10

var dockerContextName = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`)
var dockerProjectName = regexp.MustCompile(`^arr-(?:run|functional)-[0-9a-f]{12}$`)
var dockerServiceName = regexp.MustCompile(`^[a-z][a-z0-9_-]{0,63}$`)
var dockerFullID = regexp.MustCompile(`^[0-9a-f]{64}$`)
var dockerImageID = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)

type DockerBinding struct {
	Target      string `json:"target"`
	Service     string `json:"service"`
	ContainerID string `json:"container_id"`
	AdminOrigin string `json:"admin_origin"`
	AdminPort   uint16 `json:"admin_port"`
}
type DockerOptions struct {
	Context        string          `json:"context"`
	Project        string          `json:"project"`
	RunID          string          `json:"run_id"`
	Bindings       []DockerBinding `json:"bindings"`
	CommandTimeout time.Duration   `json:"command_timeout_ns"`
}
type DockerPortBinding struct {
	HostIP   string `json:"HostIp"`
	HostPort string `json:"HostPort"`
}
type dockerInspection struct {
	ID            string              `json:"container_id"`
	Project       string              `json:"project"`
	Service       string              `json:"service"`
	RunID         string              `json:"run_id"`
	Role          string              `json:"role"`
	Oneoff        string              `json:"oneoff"`
	Status        string              `json:"status"`
	Running       bool                `json:"running"`
	Paused        bool                `json:"paused"`
	Restarting    bool                `json:"restarting"`
	RestartPolicy string              `json:"restart_policy"`
	ImageID       string              `json:"image_id"`
	StartedUTC    string              `json:"started_utc"`
	FinishedUTC   string              `json:"finished_utc"`
	ExitCode      int                 `json:"exit_code"`
	RestartCount  int                 `json:"restart_count"`
	AdminBindings []DockerPortBinding `json:"admin_bindings"`
}

func (dockerInspection) RequiredKeys() []string {
	return []string{"container_id", "project", "service", "run_id", "role", "oneoff", "status", "running", "paused", "restarting", "restart_policy", "image_id", "started_utc", "finished_utc", "exit_code", "restart_count"}
}

// DockerSnapshot is diagnostic ownership/process evidence. StartedUTC is a
// daemon generation marker, not the producer phase anchor or a replica offset.
type DockerSnapshot struct {
	dockerInspection
	Target      string `json:"target"`
	Context     string `json:"context"`
	DaemonID    string `json:"daemon_id"`
	ObservedUTC string `json:"observed_utc"`
}
type ownedDockerTarget struct {
	binding    DockerBinding
	imageID    string
	startedUTC atomic.Value // string; readonly snapshots can run concurrently with Start
	busy       atomic.Bool
}
type dockerInvoke func(context.Context, []string) ([]byte, error)
type OwnedDocker struct {
	context, project, runID, endpoint, daemonID string
	timeout                                     time.Duration
	targets                                     map[string]*ownedDockerTarget
	invoke                                      dockerInvoke
	captureInvoke                               dockerInvoke // diagnostic stdout retained on failure; fixed environment commands only
}

// NewOwnedDocker only inspects existing fresh running replicas. It does not
// create resources, recreate a missing container, or acquire global cleanup rights.
func NewOwnedDocker(ctx context.Context, opts DockerOptions) (*OwnedDocker, error) {
	path, err := exec.LookPath("docker")
	if err != nil {
		return nil, ErrDockerCommand
	}
	path, err = filepath.Abs(path)
	if err != nil {
		return nil, ErrDockerCommand
	}
	return newOwnedDocker(ctx, opts, func(ctx context.Context, args []string) ([]byte, error) { return executeDocker(ctx, path, args) })
}
func newOwnedDocker(ctx context.Context, opts DockerOptions, invoke dockerInvoke) (*OwnedDocker, error) {
	if !dockerContextName.MatchString(opts.Context) || !dockerProjectName.MatchString(opts.Project) || !validControlID(opts.RunID) || opts.CommandTimeout <= 0 || opts.CommandTimeout > 5*time.Second || len(opts.Bindings) < 1 || len(opts.Bindings) > 128 || invoke == nil {
		return nil, ErrDockerOwnership
	}
	p := &OwnedDocker{context: opts.Context, project: opts.Project, runID: opts.RunID, timeout: opts.CommandTimeout, targets: make(map[string]*ownedDockerTarget, len(opts.Bindings)), invoke: invoke}
	opts.Bindings = append([]DockerBinding(nil), opts.Bindings...)
	services, ids, origins := map[string]bool{}, map[string]bool{}, map[string]bool{}
	for _, binding := range opts.Bindings {
		origin, err := controlOrigin(binding.AdminOrigin)
		if err != nil {
			return nil, ErrDockerOwnership
		}
		u, _ := url.Parse(origin)
		if !validControlID(binding.Target) || !dockerServiceName.MatchString(binding.Service) || !dockerFullID.MatchString(binding.ContainerID) || binding.AdminPort == 0 || u.Hostname() != "127.0.0.1" || p.targets[binding.Target] != nil || services[binding.Service] || ids[binding.ContainerID] || origins[origin] {
			return nil, ErrDockerOwnership
		}
		binding.AdminOrigin = origin
		p.targets[binding.Target] = &ownedDockerTarget{binding: binding}
		services[binding.Service] = true
		ids[binding.ContainerID] = true
		origins[origin] = true
	}
	endpoint, daemon, err := p.fingerprint(ctx)
	if err != nil {
		return nil, err
	}
	if !localDockerEndpoint(endpoint) {
		return nil, ErrDockerOwnership
	}
	p.endpoint, p.daemonID = endpoint, daemon
	for _, binding := range opts.Bindings {
		target := p.targets[binding.Target]
		s, err := p.inspect(ctx, target)
		if err != nil {
			return nil, err
		}
		if err := p.validate(target, s); err != nil {
			return nil, err
		}
		if !s.Running || s.Status != "running" {
			return nil, ErrDockerState
		}
		target.imageID = s.ImageID
		target.startedUTC.Store(s.StartedUTC)
	}
	return p, nil
}

func localDockerEndpoint(endpoint string) bool {
	if strings.HasPrefix(endpoint, "npipe:////./pipe/") {
		return len(endpoint) > len("npipe:////./pipe/") && !strings.ContainsAny(endpoint, "?\r\n#")
	}
	u, err := url.Parse(endpoint)
	return err == nil && u.Scheme == "unix" && u.Host == "" && strings.HasPrefix(u.Path, "/") && len(u.Path) > 1 && u.User == nil && u.RawQuery == "" && !u.ForceQuery && u.Fragment == ""
}
func (p *OwnedDocker) command(ctx context.Context, args ...string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	ctx, cancel := context.WithTimeout(ctx, p.timeout)
	defer cancel()
	data, err := p.invoke(ctx, append([]string{"--context", p.context}, args...))
	if ctx.Err() != nil {
		return nil, errors.Join(ErrDockerCommand, ctx.Err())
	}
	if err != nil {
		if errors.Is(err, ErrDockerOutput) {
			return nil, ErrDockerOutput
		}
		return nil, ErrDockerCommand
	}
	if len(data) > maxDockerStdout || !utf8.Valid(data) {
		return nil, ErrDockerOutput
	}
	return data, nil
}
func (p *OwnedDocker) jsonString(ctx context.Context, args ...string) (string, error) {
	data, err := p.command(ctx, args...)
	if err != nil {
		return "", err
	}
	value, err := strictJSON(data)
	if err != nil {
		return "", ErrDockerOutput
	}
	s, ok := value.(string)
	if !ok || strings.TrimSpace(s) == "" || len(s) > 2048 {
		return "", ErrDockerOutput
	}
	return s, nil
}
func (p *OwnedDocker) fingerprint(ctx context.Context) (string, string, error) {
	endpoint, err := p.jsonString(ctx, "context", "inspect", "--format", "{{json .Endpoints.docker.Host}}", p.context)
	if err != nil {
		return "", "", err
	}
	daemon, err := p.jsonString(ctx, "info", "--format", "{{json .ID}}")
	if err != nil {
		return "", "", err
	}
	return endpoint, daemon, nil
}
func (p *OwnedDocker) verifyDaemon(ctx context.Context) error {
	endpoint, daemon, err := p.fingerprint(ctx)
	if err != nil {
		return err
	}
	if endpoint != p.endpoint || daemon != p.daemonID {
		return fmt.Errorf("%w: context endpoint or daemon changed", ErrDockerOwnership)
	}
	return nil
}

func inspectionFormat(port uint16) string {
	// Whitelist fields: never collect Env or full arbitrary Config/Labels.
	return `{"container_id":{{json .Id}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},"run_id":{{json (index .Config.Labels "io.arr.run-id")}},"role":{{json (index .Config.Labels "io.arr.role")}},"oneoff":{{json (index .Config.Labels "com.docker.compose.oneoff")}},"status":{{json .State.Status}},"running":{{json .State.Running}},"paused":{{json .State.Paused}},"restarting":{{json .State.Restarting}},"restart_policy":{{json .HostConfig.RestartPolicy.Name}},"image_id":{{json .Image}},"started_utc":{{json .State.StartedAt}},"finished_utc":{{json .State.FinishedAt}},"exit_code":{{json .State.ExitCode}},"restart_count":{{json .RestartCount}},"admin_bindings":{{json (index .NetworkSettings.Ports "` + strconv.Itoa(int(port)) + `/tcp")}}}`
}
func (p *OwnedDocker) inspect(ctx context.Context, target *ownedDockerTarget) (dockerInspection, error) {
	data, err := p.command(ctx, "container", "inspect", "--format", inspectionFormat(target.binding.AdminPort), target.binding.ContainerID)
	if err != nil {
		return dockerInspection{}, err
	}
	value, err := strictJSON(data)
	if err != nil {
		return dockerInspection{}, ErrDockerOutput
	}
	object, ok := value.(map[string]any)
	if !ok {
		return dockerInspection{}, ErrDockerOutput
	}
	if _, ok := object["admin_bindings"]; !ok {
		return dockerInspection{}, ErrDockerOutput
	}
	if ports, ok := object["admin_bindings"].([]any); ok {
		for _, port := range ports {
			entry, ok := port.(map[string]any)
			if !ok || len(entry) != 2 {
				return dockerInspection{}, ErrDockerOutput
			}
			if _, ok := entry["HostIp"].(string); !ok {
				return dockerInspection{}, ErrDockerOutput
			}
			if _, ok := entry["HostPort"].(string); !ok {
				return dockerInspection{}, ErrDockerOutput
			}
		}
	}
	var s dockerInspection
	if contracts.DecodeStrict(data, &s) != nil {
		return dockerInspection{}, ErrDockerOutput
	}
	return s, nil
}
func (p *OwnedDocker) validate(target *ownedDockerTarget, s dockerInspection) error {
	b := target.binding
	if s.ID != b.ContainerID || s.Project != p.project || s.Service != b.Service || s.RunID != p.runID || s.Role != "replica" || strings.ToLower(s.Oneoff) != "false" || s.RestartPolicy != "no" || !dockerImageID.MatchString(s.ImageID) || target.imageID != "" && s.ImageID != target.imageID {
		return fmt.Errorf("%w: identity, labels, restart policy or image", ErrDockerOwnership)
	}
	if s.Paused || s.Restarting || s.RestartCount != 0 || !validUTC(s.StartedUTC) || !validUTC(s.FinishedUTC) {
		return ErrDockerState
	}
	if s.Status != "running" && s.Status != "exited" || s.Running != (s.Status == "running") {
		return ErrDockerState
	}
	started, _ := time.Parse(time.RFC3339Nano, s.StartedUTC)
	if started.IsZero() {
		return ErrDockerState
	}
	if s.Running {
		if len(s.AdminBindings) != 1 || s.AdminBindings[0].HostIP != "127.0.0.1" {
			return fmt.Errorf("%w: admin binding must remain exclusive loopback", ErrDockerOwnership)
		}
		u, _ := url.Parse(b.AdminOrigin)
		if s.AdminBindings[0].HostPort != u.Port() {
			return fmt.Errorf("%w: admin port changed", ErrDockerOwnership)
		}
	}
	return nil
}

func (p *OwnedDocker) Snapshot(ctx context.Context, target string) (DockerSnapshot, error) {
	return p.snapshot(ctx, target, false)
}

// An external restart invalidates the bound process generation. Only an owned
// Start operation may verify a newer generation, then explicitly adopt it.
func (p *OwnedDocker) snapshot(ctx context.Context, target string, allowNewGeneration bool) (DockerSnapshot, error) {
	binding := p.targets[target]
	if binding == nil {
		return DockerSnapshot{}, ErrDockerOwnership
	}
	if err := p.verifyDaemon(ctx); err != nil {
		return DockerSnapshot{}, err
	}
	s, err := p.inspect(ctx, binding)
	if err != nil {
		return DockerSnapshot{}, err
	}
	if err := p.validate(binding, s); err != nil {
		return DockerSnapshot{}, err
	}
	if !allowNewGeneration && s.StartedUTC != binding.startedUTC.Load().(string) {
		return DockerSnapshot{}, fmt.Errorf("%w: unexpected container boot generation", ErrDockerState)
	}
	return DockerSnapshot{dockerInspection: s, Target: target, Context: p.context, DaemonID: p.daemonID, ObservedUTC: time.Now().UTC().Format(time.RFC3339Nano)}, nil
}
func (p *OwnedDocker) Stop(ctx context.Context, target string) error {
	return p.change(ctx, target, false)
}
func (p *OwnedDocker) Start(ctx context.Context, target string) error {
	return p.change(ctx, target, true)
}
func (p *OwnedDocker) change(ctx context.Context, target string, start bool) error {
	binding := p.targets[target]
	if binding == nil {
		return ErrDockerOwnership
	}
	if !binding.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer binding.busy.Store(false)
	before, err := p.Snapshot(ctx, target)
	if err != nil {
		return err
	}
	if before.Running == start || before.StartedUTC != binding.startedUTC.Load().(string) {
		return ErrDockerState
	}
	var reply []byte
	if start {
		reply, err = p.command(ctx, "container", "start", binding.binding.ContainerID)
	} else {
		reply, err = p.command(ctx, "container", "stop", "--timeout", "0", binding.binding.ContainerID)
	}
	if err != nil {
		return err
	}
	if strings.TrimSpace(string(reply)) != binding.binding.ContainerID {
		return ErrDockerOutput
	}
	after, err := p.snapshot(ctx, target, start)
	if err != nil {
		return err
	}
	if after.Running != start {
		return ErrDockerState
	}
	if start {
		if after.StartedUTC == before.StartedUTC {
			return ErrDockerState
		}
		binding.startedUTC.Store(after.StartedUTC)
	} else {
		finished, _ := time.Parse(time.RFC3339Nano, after.FinishedUTC)
		if finished.IsZero() {
			return ErrDockerState
		}
	}
	return nil
}

type boundedDockerOutput struct {
	buffer   bytes.Buffer
	limit    int
	overflow bool
	cancel   context.CancelFunc
}

func (b *boundedDockerOutput) Write(data []byte) (int, error) {
	if len(data) > b.limit-b.buffer.Len() {
		b.overflow = true
		b.cancel()
		return 0, ErrDockerOutput
	}
	return b.buffer.Write(data)
}

// executeDocker kills only its CLI child on cancellation/overflow. A dispatched
// daemon operation may still have taken effect; no rollback/retry is implied.
func executeDocker(ctx context.Context, path string, args []string) ([]byte, error) {
	raw, err := executeDockerCaptured(ctx, path, args)
	if err != nil {
		return nil, err
	}
	return raw, nil
}

// Capture preserves bounded stdout independently of exit/encoding validity.
// Existing command callers still discard failed output through executeDocker.
func executeDockerCaptured(ctx context.Context, path string, args []string) ([]byte, error) {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	stdout := &boundedDockerOutput{limit: maxDockerStdout, cancel: cancel}
	stderr := &boundedDockerOutput{limit: maxDockerStderr, cancel: cancel}
	cmd := exec.CommandContext(ctx, path, args...)
	cmd.Stdout = stdout
	cmd.Stderr = stderr
	cmd.WaitDelay = time.Second
	err := cmd.Run()
	raw := bytes.Clone(stdout.buffer.Bytes())
	if stdout.overflow || stderr.overflow {
		return raw, ErrDockerOutput
	}
	if ctx.Err() != nil {
		return raw, ctx.Err()
	}
	if err != nil {
		return raw, ErrDockerCommand
	}
	return raw, nil
}

var _ ProcessControl = (*OwnedDocker)(nil)
