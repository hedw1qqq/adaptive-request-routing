package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestEnvironmentCommandFailureHelper(t *testing.T) {
	if os.Getenv("ARR_ENV_CAPTURE_HELPER") != "1" {
		return
	}
	_, _ = os.Stdout.Write([]byte{0xff, 'x'})
	os.Exit(7)
}

func TestEnvironmentNativeFailedStdoutIsRetainedOnlyByCapture(t *testing.T) {
	t.Setenv("ARR_ENV_CAPTURE_HELPER", "1")
	path, e := os.Executable()
	if e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	args := []string{"-test.run=^TestEnvironmentCommandFailureHelper$"}
	raw, e := executeDockerCaptured(ctx, path, args)
	if !errors.Is(e, ErrDockerCommand) || string(raw) != string([]byte{0xff, 'x'}) {
		t.Fatalf("failed native stdout lost: %x %v", raw, e)
	}
	strict, e := executeDocker(ctx, path, args)
	if !errors.Is(e, ErrDockerCommand) || strict != nil {
		t.Fatal("existing strict executor semantics changed", e)
	}
}

func TestEnvironmentCaptureRejectsUnregisteredCommandBeforeInvoke(t *testing.T) {
	called := false
	d := &OwnedDocker{invoke: func(context.Context, []string) ([]byte, error) { called = true; return nil, nil }}
	for _, args := range [][]string{{"info", "--format", "{{json .}}"}, {"container", "exec", "foreign"}, {"version"}} {
		if _, e := captureEnvironmentCommand(context.Background(), d, 8192, args...); !errors.Is(e, ErrDockerOwnership) {
			t.Fatal("unregistered diagnostic command accepted", e)
		}
	}
	if called {
		t.Fatal("command guard ran after invoke")
	}
}

func TestEnvironmentCapturePinsDaemonAndRetainsBoundedFailure(t *testing.T) {
	for _, mode := range []string{"normal", "changed", "oversize", "cancelled", "utf8", "command_error"} {
		t.Run(mode, func(t *testing.T) {
			opts, fake := dockerFixture()
			fake.daemon = "daemon-test"
			i, v := environmentFixture()
			invoke := func(ctx context.Context, args []string) ([]byte, error) {
				if len(args) > 4 && args[2] == "info" && args[4] == engineInfoFormat {
					if mode == "utf8" {
						return []byte{0xff}, nil
					}
					if mode == "command_error" {
						return []byte("partial stdout"), ErrDockerCommand
					}
					if mode == "oversize" {
						return []byte(strings.Repeat("x", 9000)), nil
					}
					return json.Marshal(i)
				}
				if len(args) > 4 && args[2] == "version" {
					return json.Marshal(v)
				}
				if len(args) > 4 && args[2] == "compose" {
					if mode == "changed" {
						fake.daemon = "foreign"
					}
					return []byte("2.38.2\n"), nil
				}
				return fake.invoke(ctx, args)
			}
			d, e := newOwnedDocker(context.Background(), opts, invoke)
			if e != nil {
				t.Fatal(e)
			}
			owner := &ComposeOwner{daemon: d, opts: ComposeOwnerOptions{RunID: opts.RunID, Deployment: ComposeDeploymentOptions{Project: opts.Project}}}
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			if mode == "cancelled" {
				cancel()
			}
			r, e := observeEnvironment(ctx, owner, "before")
			if mode == "normal" {
				if e != nil || r.Engine == nil || r.Runner == nil || r.Failure != nil || r.RuntimeVerified || r.ResearchResults || r.EndpointSHA256 == "" {
					t.Fatal("missing capture", e)
				}
			} else if e == nil || r.Failure == nil || r.Engine != nil {
				t.Fatal("invalid capture trusted", e)
			}
			if mode == "changed" && !errors.Is(e, ErrDockerOwnership) {
				t.Fatal("daemon change not ownership error", e)
			}
			if mode == "oversize" && len(r.InfoBytes) != 8193 {
				t.Fatal("failure payload not bounded")
			}
			if mode == "utf8" && string(r.InfoBytes) != string([]byte{0xff}) {
				t.Fatal("invalid UTF-8 diagnostics discarded")
			}
			if mode == "command_error" && string(r.InfoBytes) != "partial stdout" {
				t.Fatal("failed-command diagnostics discarded")
			}
		})
	}
}

func TestEnvironmentRunnerNativeValuesAndUnknownReasons(t *testing.T) {
	r := observeRunnerEnvironment()
	if r.GOOS != runtime.GOOS || r.GOARCH != runtime.GOARCH || r.GoVersion != runtime.Version() || r.GOMAXPROCS < 1 || r.AvailableLogicalCPUs < 1 || r.CPUCountScope != "process_start_available_logical_cpus" {
		t.Fatal("invented runner platform")
	}
	if r.Virtualization != nil || r.PowerPlan != nil || r.Isolation != nil {
		t.Fatal("unobserved host facts promoted")
	}
	if runtime.GOOS == "windows" || runtime.GOOS == "linux" {
		for _, field := range []struct {
			name    string
			missing bool
		}{{"kernel", r.Kernel == nil}, {"cpu_model", r.CPUModel == nil}, {"ram_bytes", r.RAMBytes == nil}} {
			if field.missing && r.Reasons[field.name] == "" {
				t.Fatal("unexplained native host unknown")
			}
			if !field.missing && r.Reasons[field.name] != "" {
				t.Fatal("contradictory host reason")
			}
		}
	}
}

func environmentFixture() (map[string]any, map[string]any) {
	return map[string]any{"daemon_id": "daemon-test", "server_version": "28.3.2", "os_type": "linux", "os": "Docker Desktop", "architecture": "x86_64", "kernel": "6-test", "logical_cpus": 12, "ram_bytes": 1 << 30, "cgroup_version": "1", "cgroup_driver": "cgroupfs"},
		map[string]any{"client_version": "28.3.2", "client_goos": "windows", "client_goarch": "amd64", "client_api_version": "1.51", "server_version": "28.3.2", "server_goos": "linux", "server_goarch": "amd64", "server_api_version": "1.51"}
}

func TestEnvironmentDecoderIdentityVersionsAndUnknowns(t *testing.T) {
	i, v := environmentFixture()
	b, _ := json.Marshal(i)
	versions, _ := json.Marshal(v)
	e, err := parseEngineEnvironment(b, versions, []byte("2.38.2-desktop.1\n"), "daemon-test")
	if err != nil {
		t.Fatal(err)
	}
	if e.Kernel == nil || *e.Kernel != "6-test" || e.RAMBytes != 1<<30 || e.CgroupVersion == nil || *e.CgroupVersion != "1" || e.Virtualization != nil || e.Reasons["virtualization"] != "not_observed" {
		t.Fatal("wrong source/unknown projection")
	}
	i["kernel"], i["cgroup_version"] = "", "7"
	b, _ = json.Marshal(i)
	e, err = parseEngineEnvironment(b, versions, []byte("2.38.2\n"), "daemon-test")
	if err != nil || e.Kernel != nil || e.CgroupVersion != nil || e.Reasons["cgroup_version"] == "" {
		t.Fatal("unknown guessed", err)
	}
}

func TestEnvironmentDecoderRejectsUnsafeOrContradictoryRaw(t *testing.T) {
	for _, mutation := range []string{"daemon", "version", "os", "cpus", "ram", "bool", "extra", "duplicate", "oversize", "utf8", "compose"} {
		t.Run(mutation, func(t *testing.T) {
			i, v := environmentFixture()
			switch mutation {
			case "daemon":
				i["daemon_id"] = "foreign"
			case "version":
				v["server_version"] = "29.0.0"
			case "os":
				i["os_type"] = "windows"
			case "cpus":
				i["logical_cpus"] = 0
			case "ram":
				i["ram_bytes"] = 0
			case "bool":
				i["logical_cpus"] = true
			case "extra":
				i["Env"] = "unregistered"
			}
			b, _ := json.Marshal(i)
			versions, _ := json.Marshal(v)
			compose := []byte("2.38.2\n")
			switch mutation {
			case "duplicate":
				b = []byte(strings.Replace(string(b), "{", "{\"daemon_id\":\"daemon-test\",", 1))
			case "oversize":
				b = []byte(strings.Repeat("x", 8193))
			case "utf8":
				b = []byte{0xff}
			case "compose":
				compose = []byte(strings.Repeat("x", 129))
			}
			if _, e := parseEngineEnvironment(b, versions, compose, "daemon-test"); e == nil {
				t.Fatal("unsafe/contradictory engine observation accepted")
			}
		})
	}
}
