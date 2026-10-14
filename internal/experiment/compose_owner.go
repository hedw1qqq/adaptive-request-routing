package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"sync/atomic"
	"time"
)

var ErrComposeOwnership = errors.New("compose: ownership, creation or cleanup unverified")

type ComposeOwnerOptions struct {
	Context, RunID string
	Deployment     ComposeDeploymentOptions
	CommandTimeout time.Duration
	Record         func(ComposeOwnership) error
}
type ComposeOwnership struct {
	SchemaVersion    int               `json:"schema_version"`
	ProtocolVersion  int               `json:"protocol_version"`
	Phase            string            `json:"phase"`
	Project          string            `json:"project"`
	RunID            string            `json:"run_id"`
	Context          string            `json:"context"`
	DaemonID         string            `json:"daemon_id"`
	ContainerIDs     map[string]string `json:"container_ids"`
	NetworkIDs       map[string]string `json:"network_ids"`
	CreationVerified bool              `json:"creation_verified"`
	CleanupVerified  bool              `json:"cleanup_verified"`
}

// ComposeOwner owns one fresh project, not general rights over matching labels.
// A failed Create can have partial effects; caller must invoke Cleanup using an
// independent context, including when the original context has been canceled.
type ComposeOwner struct {
	busy                     atomic.Bool
	opts                     ComposeOwnerOptions
	deployment               ComposeDeployment
	daemon                   *OwnedDocker
	compose                  dockerInvoke
	expected                 map[string]string // service -> inspected immutable image ID
	containers               map[string]string
	networks                 map[string]string
	generations              map[string]string // initial owned starts, including auxiliary services
	processes                *OwnedDocker      // replica generation updated only by verified controller Start
	claimed, created, closed bool
	uncertainCreation        bool
}

func NewComposeOwner(ctx context.Context, c Config, o ComposeOwnerOptions, token string) (*ComposeOwner, error) {
	if !validRelayToken(token) {
		return nil, ErrComposeOwnership
	}
	path, err := exec.LookPath("docker")
	if err != nil {
		return nil, ErrDockerCommand
	}
	path, err = filepath.Abs(path)
	if err != nil {
		return nil, ErrDockerCommand
	}
	owner, err := newComposeOwner(ctx, c, o, func(ctx context.Context, args []string) ([]byte, error) { return executeDocker(ctx, path, args) }, func(ctx context.Context, args []string) ([]byte, error) {
		return executeCompose(ctx, path, args, token)
	})
	if err == nil {
		owner.daemon.captureInvoke = func(ctx context.Context, args []string) ([]byte, error) {
			return executeDockerCaptured(ctx, path, args)
		}
	}
	return owner, err
}

func newComposeOwner(ctx context.Context, c Config, o ComposeOwnerOptions, invoke, compose dockerInvoke) (*ComposeOwner, error) {
	deadline, ok := ctx.Deadline()
	if !ok || ctx.Err() != nil || time.Until(deadline) > 15*time.Minute || !dockerContextName.MatchString(o.Context) || o.CommandTimeout <= 0 || o.CommandTimeout > 5*time.Second || o.Record == nil || invoke == nil || compose == nil {
		return nil, ErrComposeOwnership
	}
	d, err := BuildComposeDeployment(c, o.RunID, o.Deployment)
	if err != nil {
		return nil, err
	}
	if err := exactComposeFile(filepath.Join(o.Deployment.Directory, "compose.json"), d.JSON); err != nil {
		return nil, err
	}
	raw, err := json.Marshal(c)
	if err != nil {
		return nil, err
	}
	if err := exactComposeFile(filepath.Join(o.Deployment.Directory, "input", "resolved-config.json"), raw); err != nil {
		return nil, err
	}
	p := &ComposeOwner{opts: o, deployment: d, daemon: &OwnedDocker{context: o.Context, project: o.Deployment.Project, runID: o.RunID, timeout: o.CommandTimeout, invoke: invoke}, compose: compose, expected: map[string]string{}, containers: map[string]string{}, networks: map[string]string{}, generations: map[string]string{}}
	p.daemon.endpoint, p.daemon.daemonID, err = p.daemon.fingerprint(ctx)
	if err != nil {
		return nil, err
	}
	ids, err := p.projectIDs(ctx)
	if err != nil || len(ids) != 0 {
		return nil, errors.Join(ErrComposeOwnership, err)
	}
	for _, kind := range []string{"data", "clock", "control"} {
		out, err := p.daemon.command(ctx, "network", "ls", "-q", "--no-trunc", "--filter", "name=^"+o.Deployment.Project+"-"+kind+"$")
		if err != nil || strings.TrimSpace(string(out)) != "" {
			return nil, errors.Join(ErrComposeOwnership, err)
		}
	}
	var spec struct {
		Services map[string]struct{ Image string }
	}
	if err := json.Unmarshal(d.JSON, &spec); err != nil {
		return nil, err
	}
	cache := map[string]string{}
	for service, s := range spec.Services {
		id := cache[s.Image]
		if id == "" {
			// Container.Image names the selected input image/index ID. A
			// platform-specific inspect returns a different child manifest ID.
			id, err = p.daemon.jsonString(ctx, "image", "inspect", "--format", "{{json .Id}}", s.Image)
			if err != nil || !dockerImageID.MatchString(id) {
				return nil, errors.Join(ErrComposeOwnership, err)
			}
			cache[s.Image] = id
		}
		p.expected[service] = id
	}
	return p, nil
}

func exactComposeFile(path string, want []byte) error {
	f, err := os.Open(path)
	if err != nil {
		return errors.Join(ErrComposeOwnership, err)
	}
	defer f.Close()
	stat, err := f.Stat()
	if err != nil || !stat.Mode().IsRegular() || stat.Size() > MaxConfigBytes {
		return ErrComposeOwnership
	}
	raw, err := io.ReadAll(io.LimitReader(f, MaxConfigBytes+1))
	if err != nil || !bytes.Equal(bytes.Trim(raw, " \t\r\n"), want) {
		return ErrComposeOwnership
	}
	return nil
}

func executeCompose(ctx context.Context, path string, args []string, token string) ([]byte, error) {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	out, logs := &boundedDockerOutput{limit: maxDockerStdout, cancel: cancel}, &boundedDockerOutput{limit: maxDockerStderr, cancel: cancel}
	cmd := exec.CommandContext(ctx, path, args...)
	for _, entry := range os.Environ() {
		if !strings.HasPrefix(entry, "ARR_CLOCK_TOKEN=") {
			cmd.Env = append(cmd.Env, entry)
		}
	}
	cmd.Env = append(cmd.Env, "ARR_CLOCK_TOKEN="+token)
	cmd.Stdout, cmd.Stderr, cmd.WaitDelay = out, logs, time.Second
	err := cmd.Run()
	if out.overflow || logs.overflow {
		return nil, ErrDockerOutput
	}
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	if err != nil {
		return nil, ErrDockerCommand
	}
	return bytes.Clone(out.buffer.Bytes()), nil
}

func (p *ComposeOwner) projectIDs(ctx context.Context) ([]string, error) {
	if err := p.daemon.verifyDaemon(ctx); err != nil {
		return nil, err
	}
	raw, err := p.daemon.command(ctx, "ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project="+p.opts.Deployment.Project)
	if err != nil {
		return nil, err
	}
	ids := strings.Fields(string(raw))
	if len(ids) > len(p.expected) && len(p.expected) > 0 {
		return nil, ErrComposeOwnership
	}
	for _, id := range ids {
		if !dockerFullID.MatchString(id) {
			return nil, ErrComposeOwnership
		}
	}
	return ids, nil
}

func (p *ComposeOwner) record(phase string, cleanup bool) error {
	containers, networks := map[string]string{}, map[string]string{}
	for k, v := range p.containers {
		containers[k] = v
	}
	for k, v := range p.networks {
		networks[k] = v
	}
	return p.opts.Record(ComposeOwnership{1, 2, phase, p.opts.Deployment.Project, p.opts.RunID, p.opts.Context, p.daemon.daemonID, containers, networks, p.created, cleanup})
}

func (p *ComposeOwner) inspectContainer(ctx context.Context, id string) (dockerInspection, error) {
	if err := p.daemon.verifyDaemon(ctx); err != nil {
		return dockerInspection{}, err
	}
	s, err := p.daemon.inspect(ctx, &ownedDockerTarget{binding: DockerBinding{ContainerID: id}})
	if err != nil {
		return s, err
	}
	role := s.Service
	if _, ok := p.expected[s.Service]; !ok {
		return s, ErrComposeOwnership
	}
	if s.Service != "router" && s.Service != "generator" && s.Service != "clock-relay" && s.Service != "prometheus" && s.Service != "grafana" {
		role = "replica"
	}
	if s.ID != id || s.Project != p.opts.Deployment.Project || s.RunID != p.opts.RunID || s.Role != role || s.ImageID != p.expected[s.Service] || strings.ToLower(s.Oneoff) != "false" || s.RestartPolicy != "no" || s.RestartCount != 0 || s.Paused || s.Restarting {
		return s, ErrComposeOwnership
	}
	if known := p.containers[s.Service]; known != "" && known != id {
		return s, ErrComposeOwnership
	}
	generation := p.generations[s.Service]
	if p.processes != nil {
		if target := p.processes.targets[s.Service]; target != nil {
			generation = target.startedUTC.Load().(string)
		}
	}
	if generation != "" && s.StartedUTC != generation {
		return s, errors.Join(ErrComposeOwnership, ErrDockerState)
	}
	return s, nil
}

func (p *ComposeOwner) discover(ctx context.Context) error {
	ids, err := p.projectIDs(ctx)
	if err != nil {
		return err
	}
	for _, id := range ids {
		s, err := p.inspectContainer(ctx, id)
		if err != nil {
			return err
		}
		if p.containers[s.Service] != "" && p.containers[s.Service] != id {
			return ErrComposeOwnership
		}
		p.containers[s.Service] = id
	}
	networkList, err := p.daemon.command(ctx, "network", "ls", "-q", "--no-trunc", "--filter", "label=com.docker.compose.project="+p.opts.Deployment.Project)
	if err != nil {
		return err
	}
	for _, networkID := range strings.Fields(string(networkList)) {
		if !dockerFullID.MatchString(networkID) {
			return ErrComposeOwnership
		}
		var n struct {
			ID, Name   string
			Labels     map[string]string
			Internal   bool
			Containers map[string]json.RawMessage
		}
		raw, err := p.daemon.command(ctx, "network", "inspect", "--format", "{{json .}}", networkID)
		if err != nil {
			return err
		}
		if json.Unmarshal(raw, &n) != nil {
			return ErrComposeOwnership
		}
		kind := strings.TrimPrefix(n.Name, p.opts.Deployment.Project+"-")
		if (kind != "data" && kind != "clock" && kind != "control") || n.ID != networkID || n.Labels["com.docker.compose.project"] != p.opts.Deployment.Project || n.Labels["io.arr.run-id"] != p.opts.RunID || n.Internal != (kind == "clock") {
			return ErrComposeOwnership
		}
		if known := p.networks[kind]; known != "" && known != n.ID {
			return ErrComposeOwnership
		}
		for id := range n.Containers {
			found := false
			for _, known := range p.containers {
				found = found || id == known
			}
			if !found {
				return ErrComposeOwnership
			}
		}
		p.networks[kind] = n.ID
	}
	return nil
}

func (p *ComposeOwner) Create(ctx context.Context) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	if p.claimed || p.closed {
		return ErrComposeOwnership
	}
	if err := p.daemon.verifyDaemon(ctx); err != nil {
		return err
	}
	ids, err := p.projectIDs(ctx)
	if err != nil || len(ids) != 0 {
		return errors.Join(ErrComposeOwnership, err)
	}
	if err := exactComposeFile(filepath.Join(p.opts.Deployment.Directory, "compose.json"), p.deployment.JSON); err != nil {
		return err
	}
	if err := p.record("creation_intent", false); err != nil {
		return err
	}
	p.claimed = true // Never retry an uncertain dispatch in this owner.
	if err := p.daemon.verifyDaemon(ctx); err != nil {
		return err
	}
	opctx, cancel := context.WithTimeout(ctx, 2*time.Minute)
	defer cancel()
	args := []string{"--context", p.opts.Context, "compose", "-p", p.opts.Deployment.Project, "-f", filepath.Join(p.opts.Deployment.Directory, "compose.json"), "create", "--no-build", "--pull", "never"}
	_, createErr := p.compose(opctx, args)
	p.uncertainCreation = errors.Is(createErr, context.Canceled) || errors.Is(createErr, context.DeadlineExceeded) || errors.Is(createErr, ErrDockerOutput)
	inspectErr := p.discover(ctx)
	if createErr != nil || inspectErr != nil {
		return errors.Join(ErrComposeOwnership, createErr, inspectErr)
	}
	if len(p.containers) != len(p.expected) || len(p.networks) != 3 {
		return ErrComposeOwnership
	}
	for _, id := range p.containers {
		s, err := p.inspectContainer(ctx, id)
		if err != nil || s.Status != "created" || s.Running {
			return errors.Join(ErrComposeOwnership, err)
		}
	}
	p.created = true
	return p.record("created", false)
}

// Start never starts the generator: that transition belongs exclusively to
// StartDockerProducer, after readiness and initial-state ACKs.
func (p *ComposeOwner) Start(ctx context.Context, service string) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	if !p.created || p.closed || service == "generator" {
		return ErrComposeOwnership
	}
	id := p.containers[service]
	if id == "" {
		return ErrComposeOwnership
	}
	s, err := p.inspectContainer(ctx, id)
	if err != nil || s.Status != "created" || s.Running {
		return errors.Join(ErrComposeOwnership, err)
	}
	raw, err := p.daemon.command(ctx, "container", "start", id)
	if err != nil || strings.TrimSpace(string(raw)) != id {
		return errors.Join(ErrComposeOwnership, err)
	}
	s, err = p.inspectContainer(ctx, id)
	if err != nil || !s.Running || s.Status != "running" {
		return errors.Join(ErrComposeOwnership, err)
	}
	if !validUTC(s.StartedUTC) || s.StartedUTC == "0001-01-01T00:00:00Z" {
		return ErrComposeOwnership
	}
	p.generations[service] = s.StartedUTC
	return p.record("started_"+service, false)
}

func (p *ComposeOwner) ContainerID(service string) (string, error) {
	if !p.busy.CompareAndSwap(false, true) {
		return "", ErrDockerBusy
	}
	defer p.busy.Store(false)
	id := p.containers[service]
	if !p.created || p.closed || id == "" {
		return "", ErrComposeOwnership
	}
	return id, nil
}

// Adoption must not bless an external restart between initial Start and the
// process adapter constructor. Later changes come from its verified Start only.
func (p *ComposeOwner) bindProcesses(processes *OwnedDocker) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	if processes == nil || p.processes != nil || !p.created || p.closed {
		return ErrComposeOwnership
	}
	for service, target := range processes.targets {
		generation := p.generations[service]
		if generation == "" || generation != target.startedUTC.Load().(string) || target.binding.ContainerID != p.containers[service] {
			return ErrComposeOwnership
		}
	}
	p.processes = processes
	return nil
}

func (p *ComposeOwner) Cleanup(ctx context.Context) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	if _, bounded := ctx.Deadline(); !bounded || ctx.Err() != nil {
		return ErrComposeOwnership
	}
	if p.closed {
		if p.uncertainCreation {
			return ErrComposeOwnership
		}
		return nil
	}
	if !p.claimed {
		p.closed = true
		return p.record("unused", true)
	}
	if err := p.discover(ctx); err != nil {
		return errors.Join(ErrComposeOwnership, err)
	}
	services := make([]string, 0, len(p.containers))
	for service := range p.containers {
		services = append(services, service)
	}
	sort.Strings(services)
	for _, service := range services {
		id := p.containers[service]
		s, err := p.inspectContainer(ctx, id)
		if err != nil {
			return err
		}
		if s.Running {
			if _, err := p.daemon.command(ctx, "container", "stop", "--timeout", "2", id); err != nil {
				return err
			}
			s, err = p.inspectContainer(ctx, id)
			if err != nil || s.Running {
				return errors.Join(ErrComposeOwnership, err)
			}
		}
		if err := p.daemon.verifyDaemon(ctx); err != nil {
			return err
		}
		reply, err := p.daemon.command(ctx, "container", "rm", id)
		if err != nil || strings.TrimSpace(string(reply)) != id {
			return errors.Join(ErrComposeOwnership, err)
		}
		delete(p.containers, service)
	}
	for _, kind := range []string{"data", "clock", "control"} {
		id := p.networks[kind]
		if id == "" {
			continue
		}
		if err := p.daemon.verifyDaemon(ctx); err != nil {
			return err
		}
		var n struct {
			ID         string
			Labels     map[string]string
			Containers map[string]json.RawMessage
		}
		raw, err := p.daemon.command(ctx, "network", "inspect", "--format", "{{json .}}", id)
		if err != nil || json.Unmarshal(raw, &n) != nil || n.ID != id || n.Labels["com.docker.compose.project"] != p.opts.Deployment.Project || n.Labels["io.arr.run-id"] != p.opts.RunID || len(n.Containers) != 0 {
			return errors.Join(ErrComposeOwnership, err)
		}
		reply, err := p.daemon.command(ctx, "network", "rm", id)
		if err != nil || strings.TrimSpace(string(reply)) != id {
			return errors.Join(ErrComposeOwnership, err)
		}
		delete(p.networks, kind)
	}
	ids, err := p.projectIDs(ctx)
	if err != nil || len(ids) != 0 {
		return errors.Join(ErrComposeOwnership, err)
	}
	networkList, err := p.daemon.command(ctx, "network", "ls", "-q", "--no-trunc", "--filter", "label=com.docker.compose.project="+p.opts.Deployment.Project)
	if err != nil || len(strings.Fields(string(networkList))) != 0 {
		return errors.Join(ErrComposeOwnership, err)
	}
	p.closed = true
	if p.uncertainCreation {
		return errors.Join(ErrComposeOwnership, p.record("removed_uncertain_dispatch", false))
	}
	return p.record("removed", true)
}

func (p *ComposeOwner) String() string {
	return fmt.Sprintf("owned Compose %s", p.opts.Deployment.Project)
}
