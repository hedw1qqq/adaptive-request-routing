package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"path"
	"slices"
	"sort"
	"strings"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

type composeBind struct {
	Type, Source, Target string
	ReadOnly             bool `json:"read_only"`
}
type composeServiceSettings struct {
	Entrypoint  []string          `json:"entrypoint"`
	Command     []string          `json:"command"`
	CPUs        string            `json:"cpuset"`
	MemoryBytes int64             `json:"mem_limit"`
	PIDsLimit   int64             `json:"pids_limit"`
	User        string            `json:"user"`
	ReadOnly    bool              `json:"read_only"`
	Environment map[string]string `json:"environment"`
	Networks    []string          `json:"networks"`
	Ports       []string          `json:"ports"`
	Volumes     []composeBind     `json:"volumes"`
	CPULimit    json.RawMessage   `json:"cpus,omitempty"`
	CPUQuota    json.RawMessage   `json:"cpu_quota,omitempty"`
	CPUPeriod   json.RawMessage   `json:"cpu_period,omitempty"`
}
type composeMount struct {
	Type, Source, Destination string
	RW                        bool
}
type composeActualSettings struct {
	ImageID     string                         `json:"image_id"`
	Entrypoint  []string                       `json:"entrypoint"`
	Command     []string                       `json:"command"`
	CPUs        string                         `json:"cpu_set"`
	MemoryBytes int64                          `json:"memory_bytes"`
	PIDsLimit   int64                          `json:"pids_limit"`
	User        string                         `json:"user"`
	ReadOnly    bool                           `json:"read_only"`
	Env         []string                       `json:"env"`
	Networks    map[string]json.RawMessage     `json:"networks"`
	Ports       map[string][]DockerPortBinding `json:"ports"`
	Mounts      []composeMount                 `json:"mounts"`
	Bandwidth   json.RawMessage                `json:"cpu_bandwidth"`
}

type composeCPUBandwidth struct {
	NanoCPUs int64 `json:"nano_cpus"`
	QuotaUS  int64 `json:"quota_us"`
	PeriodUS int64 `json:"period_us"`
}

func (composeCPUBandwidth) RequiredKeys() []string {
	return []string{"nano_cpus", "quota_us", "period_us"}
}

// ComposeSettingsSnapshot records requests inspected in Docker, not measured
// runtime GOMAXPROCS or scientific resource validity. No full Env is retained.
type ComposeSettingsSnapshot struct {
	Service          string               `json:"service"`
	ContainerID      string               `json:"container_id"`
	ImageID          string               `json:"image_id"`
	Entrypoint       []string             `json:"entrypoint,omitempty"`
	Command          []string             `json:"command,omitempty"`
	CPUSet           string               `json:"cpu_set"`
	MemoryBytes      int64                `json:"memory_bytes"`
	PIDsLimit        int64                `json:"pids_limit"`
	User             string               `json:"user"`
	ReadOnly         bool                 `json:"read_only"`
	EnvGOMAXPROCS    string               `json:"env_gomaxprocs"`
	Networks         []string             `json:"networks"`
	SourcePathsMatch bool                 `json:"source_paths_match"`
	CPUBandwidth     *composeCPUBandwidth `json:"cpu_bandwidth,omitempty"`
}

func verifyComposeSettings(project string, w composeServiceSettings, a composeActualSettings) (ComposeSettingsSnapshot, error) {
	var s ComposeSettingsSnapshot
	var bandwidth composeCPUBandwidth
	if len(w.CPULimit) > 0 || len(w.CPUQuota) > 0 || len(w.CPUPeriod) > 0 ||
		contracts.DecodeStrict(a.Bandwidth, &bandwidth) != nil || bandwidth.NanoCPUs != 0 ||
		(bandwidth.QuotaUS != 0 && bandwidth.QuotaUS != -1) || bandwidth.PeriodUS < 0 {
		return s, ErrComposeOwnership
	}
	s.CPUBandwidth = &bandwidth
	if len(w.Entrypoint) > 0 {
		if !slices.Equal(a.Entrypoint, w.Entrypoint) || !slices.Equal(a.Command, w.Command) {
			return s, ErrComposeOwnership
		}
		for _, mount := range a.Mounts {
			root := path.Clean(mount.Destination)
			for _, binary := range []string{"/router", "/replica", "/clock-relay"} {
				if root == "/" || root == binary || strings.HasPrefix(binary, root+"/") {
					return s, ErrComposeOwnership
				}
			}
		}
		s.Entrypoint, s.Command = slices.Clone(a.Entrypoint), slices.Clone(a.Command)
	}
	if a.CPUs != w.CPUs || a.MemoryBytes != w.MemoryBytes || a.PIDsLimit != w.PIDsLimit || a.User != w.User || a.ReadOnly != w.ReadOnly {
		return s, ErrComposeOwnership
	}
	n := 0
	for _, entry := range a.Env {
		if value, ok := strings.CutPrefix(entry, "GOMAXPROCS="); ok {
			n++
			s.EnvGOMAXPROCS = value
		}
	}
	if n != 1 || s.EnvGOMAXPROCS != w.Environment["GOMAXPROCS"] {
		return s, ErrComposeOwnership
	}
	if len(a.Networks) != len(w.Networks) {
		return s, ErrComposeOwnership
	}
	for _, kind := range w.Networks {
		name := project + "-" + kind
		if _, ok := a.Networks[name]; !ok {
			return s, ErrComposeOwnership
		}
		s.Networks = append(s.Networks, name)
	}
	sort.Strings(s.Networks)
	if len(a.Ports) != len(w.Ports) {
		return s, ErrComposeOwnership
	}
	for _, row := range w.Ports {
		parts := strings.Split(row, ":")
		if len(parts) != 3 {
			return s, ErrComposeOwnership
		}
		got := a.Ports[parts[2]+"/tcp"]
		if len(got) != 1 || got[0].HostIP != "127.0.0.1" || got[0].HostIP != parts[0] || got[0].HostPort != parts[1] {
			return s, ErrComposeOwnership
		}
	}
	binds := map[string]composeMount{}
	for _, m := range a.Mounts {
		if m.Type == "bind" {
			if _, duplicate := binds[m.Destination]; duplicate {
				return s, ErrComposeOwnership
			}
			binds[m.Destination] = m
		}
	}
	if len(binds) != len(w.Volumes) {
		return s, ErrComposeOwnership
	}
	s.SourcePathsMatch = true
	for _, m := range w.Volumes {
		got, ok := binds[m.Target]
		if !ok || got.RW == m.ReadOnly {
			return s, ErrComposeOwnership
		}
		if got.Source != m.Source {
			s.SourcePathsMatch = false
		}
	}
	s.CPUSet, s.MemoryBytes, s.PIDsLimit, s.User, s.ReadOnly = a.CPUs, a.MemoryBytes, a.PIDsLimit, a.User, a.ReadOnly
	return s, nil
}

func (p *ComposeOwner) VerifySettings(ctx context.Context, service string) (ComposeSettingsSnapshot, error) {
	var snapshot ComposeSettingsSnapshot
	if !p.busy.CompareAndSwap(false, true) {
		return snapshot, ErrDockerBusy
	}
	defer p.busy.Store(false)
	if !p.created || p.closed || p.containers[service] == "" {
		return snapshot, ErrComposeOwnership
	}
	id := p.containers[service]
	identity, err := p.inspectContainer(ctx, id)
	if err != nil {
		return snapshot, err
	}
	var spec struct {
		Services map[string]composeServiceSettings
	}
	if err := json.Unmarshal(p.deployment.JSON, &spec); err != nil {
		return snapshot, err
	}
	w, ok := spec.Services[service]
	if !ok {
		return snapshot, ErrComposeOwnership
	}
	format := `{"image_id":{{json .Image}},"entrypoint":{{json .Config.Entrypoint}},"command":{{json .Config.Cmd}},"cpu_set":{{json .HostConfig.CpusetCpus}},"memory_bytes":{{json .HostConfig.Memory}},"pids_limit":{{json .HostConfig.PidsLimit}},"user":{{json .Config.User}},"read_only":{{json .HostConfig.ReadonlyRootfs}},"env":{{json .Config.Env}},"networks":{{json .NetworkSettings.Networks}},"ports":{{json .HostConfig.PortBindings}},"mounts":{{json .Mounts}},"cpu_bandwidth":{"nano_cpus":{{json .HostConfig.NanoCpus}},"quota_us":{{json .HostConfig.CpuQuota}},"period_us":{{json .HostConfig.CpuPeriod}}}}`
	raw, err := p.daemon.command(ctx, "container", "inspect", "--format", format, id)
	if err != nil {
		return snapshot, err
	}
	var actual composeActualSettings
	if err := json.Unmarshal(raw, &actual); err != nil {
		return snapshot, errors.Join(ErrComposeOwnership, err)
	}
	if actual.ImageID != identity.ImageID {
		return snapshot, ErrComposeOwnership
	}
	snapshot, err = verifyComposeSettings(p.opts.Deployment.Project, w, actual)
	if err != nil {
		return snapshot, err
	}
	snapshot.Service, snapshot.ContainerID = service, id
	snapshot.ImageID = actual.ImageID
	return snapshot, nil
}
