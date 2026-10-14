package experiment

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"runtime"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const engineInfoFormat = `{"daemon_id":{{json .ID}},"server_version":{{json .ServerVersion}},"os_type":{{json .OSType}},"os":{{json .OperatingSystem}},"architecture":{{json .Architecture}},"kernel":{{json .KernelVersion}},"logical_cpus":{{json .NCPU}},"ram_bytes":{{json .MemTotal}},"cgroup_version":{{json .CgroupVersion}},"cgroup_driver":{{json .CgroupDriver}}}`
const engineVersionFormat = `{"client_version":{{json .Client.Version}},"client_goos":{{json .Client.Os}},"client_goarch":{{json .Client.Arch}},"client_api_version":{{json .Client.APIVersion}},"server_version":{{json .Server.Version}},"server_goos":{{json .Server.Os}},"server_goarch":{{json .Server.Arch}},"server_api_version":{{json .Server.APIVersion}}}`

type engineInfoRaw struct {
	DaemonID      string `json:"daemon_id"`
	ServerVersion string `json:"server_version"`
	OSType        string `json:"os_type"`
	OS            string `json:"os"`
	Architecture  string `json:"architecture"`
	Kernel        string `json:"kernel"`
	LogicalCPUs   uint64 `json:"logical_cpus"`
	RAMBytes      uint64 `json:"ram_bytes"`
	CgroupVersion string `json:"cgroup_version"`
	CgroupDriver  string `json:"cgroup_driver"`
}
type engineVersions struct {
	ClientVersion string `json:"client_version"`
	ClientGOOS    string `json:"client_goos"`
	ClientGOARCH  string `json:"client_goarch"`
	ClientAPI     string `json:"client_api_version"`
	ServerVersion string `json:"server_version"`
	ServerGOOS    string `json:"server_goos"`
	ServerGOARCH  string `json:"server_goarch"`
	ServerAPI     string `json:"server_api_version"`
}
type engineEnvironment struct {
	DaemonID       string            `json:"daemon_id"`
	ServerVersion  string            `json:"server_version"`
	OSType         string            `json:"os_type"`
	OS             string            `json:"os"`
	Architecture   string            `json:"architecture"`
	Kernel         *string           `json:"kernel"`
	LogicalCPUs    uint64            `json:"logical_cpus"`
	RAMBytes       uint64            `json:"ram_bytes"`
	CgroupVersion  *string           `json:"cgroup_version"`
	CgroupDriver   *string           `json:"cgroup_driver"`
	CPUModel       *string           `json:"cpu_model"`
	Versions       engineVersions    `json:"versions"`
	ComposeVersion string            `json:"compose_version"`
	Virtualization *string           `json:"virtualization"`
	PowerPlan      *string           `json:"power_plan"`
	Isolation      *string           `json:"isolation"`
	Reasons        map[string]string `json:"reasons"`
}
type runnerEnvironment struct {
	GOOS                 string            `json:"goos"`
	GOARCH               string            `json:"goarch"`
	GoVersion            string            `json:"go_version"`
	GOMAXPROCS           int               `json:"gomaxprocs"`
	AvailableLogicalCPUs int               `json:"available_logical_cpus"`
	CPUCountScope        string            `json:"cpu_count_scope"`
	Kernel               *string           `json:"kernel"`
	CPUModel             *string           `json:"cpu_model"`
	RAMBytes             *uint64           `json:"ram_bytes"`
	Virtualization       *string           `json:"virtualization"`
	PowerPlan            *string           `json:"power_plan"`
	Isolation            *string           `json:"isolation"`
	Reasons              map[string]string `json:"reasons"`
}
type environmentRecord struct {
	SchemaVersion    int                `json:"schema_version"`
	ProtocolVersion  int                `json:"protocol_version"`
	Kind             string             `json:"kind"`
	RunID            string             `json:"run_id"`
	Project          string             `json:"project"`
	Phase            string             `json:"phase"`
	ObservedUTC      string             `json:"observed_utc"`
	ReadDurationNS   int64              `json:"read_duration_ns"`
	Context          string             `json:"context"`
	EndpointSHA256   string             `json:"endpoint_sha256"`
	DaemonID         string             `json:"daemon_id"`
	InfoBytes        []byte             `json:"engine_info_bytes_base64"`
	VersionBytes     []byte             `json:"engine_version_bytes_base64"`
	ComposeBytes     []byte             `json:"compose_version_bytes_base64"`
	Engine           *engineEnvironment `json:"engine"`
	Runner           *runnerEnvironment `json:"runner"`
	Failure          *string            `json:"failure"`
	ResearchResults  bool               `json:"research_results"`
	RuntimeVerified  bool               `json:"runtime_verified"`
	ResourceVerified bool               `json:"resource_verified"`
}

func environmentText(value string, limit int, allowEmpty bool) bool {
	if !utf8.ValidString(value) || len(value) > limit || (!allowEmpty && strings.TrimSpace(value) == "") {
		return false
	}
	for _, r := range value {
		if unicode.IsControl(r) {
			return false
		}
	}
	return true
}

func decodeEnvironmentDocument(raw []byte, limit int, keys string, numeric map[string]bool, output any) error {
	if len(raw) == 0 || len(raw) > limit || !utf8.Valid(raw) {
		return ErrRuntimeCollection
	}
	v, e := strictJSON(raw)
	if e != nil {
		return ErrRuntimeCollection
	}
	m, ok := v.(map[string]any)
	fields := strings.Fields(keys)
	if !ok || len(m) != len(fields) {
		return ErrRuntimeCollection
	}
	for _, key := range fields {
		value, ok := m[key]
		if !ok || value == nil {
			return ErrRuntimeCollection
		}
		if !numeric[key] {
			s, ok := value.(string)
			if !ok || !environmentText(s, 512, true) {
				return ErrRuntimeCollection
			}
		}
	}
	if json.Unmarshal(raw, output) != nil {
		return ErrRuntimeCollection
	}
	return nil
}

func parseEngineEnvironment(info, versions, compose []byte, daemon string) (*engineEnvironment, error) {
	var i engineInfoRaw
	var v engineVersions
	if decodeEnvironmentDocument(info, 8192, "daemon_id server_version os_type os architecture kernel logical_cpus ram_bytes cgroup_version cgroup_driver", map[string]bool{"logical_cpus": true, "ram_bytes": true}, &i) != nil ||
		decodeEnvironmentDocument(versions, 4096, "client_version client_goos client_goarch client_api_version server_version server_goos server_goarch server_api_version", nil, &v) != nil || len(compose) == 0 || len(compose) > 128 {
		return nil, ErrRuntimeCollection
	}
	c := strings.TrimSpace(string(compose))
	for _, value := range []string{i.DaemonID, i.ServerVersion, i.OS, i.Architecture, v.ClientVersion, v.ClientGOOS, v.ClientGOARCH, v.ClientAPI, v.ServerVersion, v.ServerGOOS, v.ServerGOARCH, v.ServerAPI, c} {
		if !environmentText(value, 512, false) {
			return nil, ErrRuntimeCollection
		}
	}
	if i.DaemonID != daemon || i.ServerVersion != v.ServerVersion || i.OSType != "linux" || v.ServerGOOS != i.OSType ||
		(i.Architecture != "x86_64" && i.Architecture != "amd64") || v.ServerGOARCH != "amd64" || i.LogicalCPUs == 0 || i.LogicalCPUs > 65536 || i.RAMBytes == 0 {
		return nil, ErrRuntimeCollection
	}
	e := &engineEnvironment{DaemonID: i.DaemonID, ServerVersion: i.ServerVersion, OSType: i.OSType, OS: i.OS, Architecture: i.Architecture, LogicalCPUs: i.LogicalCPUs, RAMBytes: i.RAMBytes, Versions: v, ComposeVersion: c,
		Reasons: map[string]string{"cpu_model": "not_observed", "virtualization": "not_observed", "power_plan": "not_observed", "isolation": "not_observed"}}
	for _, field := range []struct {
		name, value string
		out         **string
	}{{"kernel", i.Kernel, &e.Kernel}, {"cgroup_driver", i.CgroupDriver, &e.CgroupDriver}} {
		if field.value == "" {
			e.Reasons[field.name] = "unavailable"
		} else {
			value := field.value
			*field.out = &value
		}
	}
	if i.CgroupVersion == "1" || i.CgroupVersion == "2" {
		e.CgroupVersion = &i.CgroupVersion
	} else {
		e.Reasons["cgroup_version"] = "unsupported_or_unavailable"
	}
	return e, nil
}

func observeRunnerEnvironment() runnerEnvironment {
	r := runnerEnvironment{GOOS: runtime.GOOS, GOARCH: runtime.GOARCH, GoVersion: runtime.Version(), GOMAXPROCS: runtime.GOMAXPROCS(0), AvailableLogicalCPUs: runtime.NumCPU(), CPUCountScope: "process_start_available_logical_cpus",
		Reasons: map[string]string{"virtualization": "not_observed", "power_plan": "not_observed", "isolation": "not_observed"}}
	observePlatformEnvironment(&r)
	return r
}

func observeEnvironment(ctx context.Context, owner *ComposeOwner, phase string) (r environmentRecord, result error) {
	start := time.Now()
	d := owner.daemon
	endpoint := sha256.Sum256([]byte(d.endpoint))
	r = environmentRecord{SchemaVersion: 1, ProtocolVersion: 2, Kind: "run_environment_observation", RunID: owner.opts.RunID, Project: owner.opts.Deployment.Project, Phase: phase, Context: d.context, DaemonID: d.daemonID, EndpointSHA256: hex.EncodeToString(endpoint[:])}
	defer func() {
		r.ObservedUTC = time.Now().UTC().Format(time.RFC3339Nano)
		r.ReadDurationNS = time.Since(start).Nanoseconds()
		if result != nil {
			why := "environment_observation_failed"
			r.Failure = &why
		}
	}()
	if phase != "before" && phase != "after" {
		return r, ErrRuntimeCollection
	}
	host := observeRunnerEnvironment()
	r.Runner = &host
	if e := d.verifyDaemon(ctx); e != nil {
		return r, e
	}
	var e error
	r.InfoBytes, e = captureEnvironmentCommand(ctx, d, 8192, "info", "--format", engineInfoFormat)
	if e != nil {
		return r, e
	}
	r.VersionBytes, e = captureEnvironmentCommand(ctx, d, 4096, "version", "--format", engineVersionFormat)
	if e != nil {
		return r, e
	}
	r.ComposeBytes, e = captureEnvironmentCommand(ctx, d, 128, "compose", "version", "--short")
	if e != nil {
		return r, e
	}
	r.Engine, e = parseEngineEnvironment(r.InfoBytes, r.VersionBytes, r.ComposeBytes, d.daemonID)
	if e != nil {
		return r, e
	}
	if e := d.verifyDaemon(ctx); e != nil {
		r.Engine = nil
		return r, e
	}
	return r, nil
}

func captureEnvironmentCommand(ctx context.Context, d *OwnedDocker, limit int, args ...string) ([]byte, error) {
	if len(args) != 3 || !((limit == 8192 && args[0] == "info" && args[1] == "--format" && args[2] == engineInfoFormat) ||
		(limit == 4096 && args[0] == "version" && args[1] == "--format" && args[2] == engineVersionFormat) ||
		(limit == 128 && args[0] == "compose" && args[1] == "version" && args[2] == "--short")) {
		return nil, ErrDockerOwnership
	}
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	query, cancel := context.WithTimeout(ctx, d.timeout)
	defer cancel()
	invoke := d.captureInvoke
	if invoke == nil {
		invoke = d.invoke
	}
	raw, e := invoke(query, append([]string{"--context", d.context}, args...))
	if len(raw) > limit {
		raw = raw[:limit+1]
		e = errors.Join(e, ErrRuntimeCollection)
	}
	if query.Err() != nil {
		return raw, errors.Join(ErrDockerCommand, query.Err(), e)
	}
	if e != nil && !errors.Is(e, ErrDockerOutput) && !errors.Is(e, ErrRuntimeCollection) {
		return raw, ErrDockerCommand
	}
	return raw, e
}

func captureEnvironment(ctx context.Context, owner *ComposeOwner, a *runArtifacts, phase string) error {
	if phase != "before" && phase != "after" {
		return ErrRunArtifacts
	}
	name := "environment-" + phase + ".json"
	a.allowed[name] = true
	r, e := observeEnvironment(ctx, owner, phase)
	if e != nil {
		e = errors.Join(ErrRunArtifacts, e)
	}
	return errors.Join(e, a.writeJSON(name, r, true))
}
