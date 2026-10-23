package experiment

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

func TestClockRelayDockerLive(t *testing.T)          { clockRelayDockerLive(t, false) }
func TestMonotonicClockRelayDockerLive(t *testing.T) { clockRelayDockerLive(t, true) }
func clockRelayDockerLive(t *testing.T, mono bool) {
	rootName := "ARR_DOCKER_CLOCK_FIXTURE_DIR"
	if mono {
		rootName = "ARR_DOCKER_MONOTONIC_CLOCK_FIXTURE_DIR"
	}
	root, binary := os.Getenv(rootName), os.Getenv("ARR_CLOCK_RELAY_BINARY")
	if root == "" || binary == "" {
		t.Skip("requires fresh output and compiled Linux relay executable")
	}
	var reference MonotonicExecutableReference
	if mono {
		var err error
		reference, err = LoadMonotonicExecutableReference(os.Getenv("ARR_MONOTONIC_K6_BINARY"))
		if err != nil {
			t.Fatal(err)
		}
	}
	root, err := filepath.Abs(root)
	if err != nil {
		t.Fatal(err)
	}
	binary, err = filepath.Abs(binary)
	if err != nil {
		t.Fatal(err)
	}
	if info, err := os.Stat(binary); err != nil || !info.Mode().IsRegular() {
		t.Fatal("regular Linux relay executable required", err)
	}
	if err = os.MkdirAll(root, 0755); err != nil {
		t.Fatal(err)
	}
	docker, err := exec.LookPath("docker")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 180*time.Second)
	defer cancel()
	contextRaw, err := executeDocker(ctx, docker, []string{"context", "show"})
	if err != nil {
		t.Fatal(err)
	}
	invoke := func(c context.Context, a []string) ([]byte, error) { return executeDocker(c, docker, a) }
	owner := &OwnedDocker{context: strings.TrimSpace(string(contextRaw)), timeout: 5 * time.Second, invoke: invoke}
	owner.endpoint, owner.daemonID, err = owner.fingerprint(ctx)
	if err != nil || !localDockerEndpoint(owner.endpoint) {
		t.Fatal(err)
	}
	lockRaw, err := os.ReadFile(filepath.Join("..", "..", "infra", "images.lock.json"))
	if err != nil {
		t.Fatal(err)
	}
	var lock struct {
		Images map[string]struct {
			Reference string `json:"reference"`
		} `json:"images"`
	}
	if err = json.Unmarshal(lockRaw, &lock); err != nil {
		t.Fatal(err)
	}
	k6Image, runtimeImage := lock.Images["k6"].Reference, lock.Images["runtime"].Reference
	k6ID, err := owner.jsonString(ctx, "image", "inspect", "--format", "{{json .Id}}", k6Image)
	if err != nil {
		t.Fatal("pull pinned k6 first", err)
	}
	runtimeID, err := owner.jsonString(ctx, "image", "inspect", "--format", "{{json .Id}}", runtimeImage)
	if err != nil {
		t.Fatal("pull pinned runtime first", err)
	}
	loadDir, err := filepath.Abs(filepath.Join("..", "..", "load"))
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"complete", "setup-fail"} {
		t.Run(mode, func(t *testing.T) {
			var nonce [6]byte
			var secret [32]byte
			if _, err := rand.Read(nonce[:]); err != nil {
				t.Fatal(err)
			}
			if _, err := rand.Read(secret[:]); err != nil {
				t.Fatal(err)
			}
			token, suffix := hex.EncodeToString(secret[:]), hex.EncodeToString(nonce[:])
			project, runID, network := "arr-functional-"+suffix, "functional_"+suffix, "arr-functional-"+suffix+"-clock"
			dir := filepath.Join(root, mode)
			if err := os.Mkdir(dir, 0755); err != nil {
				t.Fatal("fresh output required", err)
			}
			inputs := filepath.Join(dir, "inputs")
			if err := os.Mkdir(inputs, 0755); err != nil {
				t.Fatal(err)
			}
			write := func(name string, v any) {
				t.Helper()
				data, err := json.Marshal(v)
				if err != nil {
					t.Fatal(err)
				}
				if err = os.WriteFile(filepath.Join(dir, name), data, 0644); err != nil {
					t.Fatal(err)
				}
			}
			plan := map[string]any{"schema_version": 1, "protocol_version": 2, "run_id": runID, "endpoint": "http://127.0.0.1:1/v1/work", "workload_seed": "42", "profile": "delay", "response_bytes": 256, "long_fraction": 0, "index_offset": 0, "start_rate_rps": 30, "stages": []map[string]int{{"duration_ms": 10000, "target_rate_rps": 30}}, "preallocated_vus": 4, "max_vus": 4, "client_deadline_ms": 100, "graceful_stop_ms": 1000}
			write("inputs/load-plan.json", plan)
			write("inputs/k6-config.json", map[string]any{})
			data, err := owner.command(ctx, "network", "create", "--internal", "--label", "com.docker.compose.project="+project, "--label", "io.arr.run-id="+runID, network)
			if err != nil {
				t.Fatal(err)
			}
			networkID := strings.TrimSpace(string(data))
			if !dockerFullID.MatchString(networkID) {
				t.Fatal("invalid network ID")
			}
			type networkEvidence struct {
				ID         string                     `json:"id"`
				Project    string                     `json:"project"`
				Run        string                     `json:"run"`
				Internal   bool                       `json:"internal"`
				Containers map[string]json.RawMessage `json:"containers"`
			}
			inspectNetwork := func(c context.Context, id string, internal bool) (networkEvidence, error) {
				var n networkEvidence
				if err := owner.verifyDaemon(c); err != nil {
					return n, err
				}
				raw, err := owner.command(c, "network", "inspect", "--format", `{"id":{{json .Id}},"project":{{json (index .Labels "com.docker.compose.project")}},"run":{{json (index .Labels "io.arr.run-id")}},"internal":{{json .Internal}},"containers":{{json .Containers}}}`, id)
				if err != nil {
					return n, err
				}
				if contracts.DecodeStrict(raw, &n) != nil || n.ID != id || n.Project != project || n.Run != runID || n.Internal != internal {
					return n, ErrDockerOwnership
				}
				return n, nil
			}
			t.Cleanup(func() {
				c, stop := context.WithTimeout(context.Background(), 30*time.Second)
				defer stop()
				n, err := inspectNetwork(c, networkID, true)
				if err != nil || len(n.Containers) != 0 {
					t.Error("unknown/nonempty network retained", networkID, err)
					return
				}
				if _, err = owner.command(c, "network", "rm", networkID); err != nil {
					t.Error(err)
				}
			})
			controlNetwork := network + "-control"
			controlRaw, err := owner.command(ctx, "network", "create", "--label", "com.docker.compose.project="+project, "--label", "io.arr.run-id="+runID, controlNetwork)
			if err != nil {
				t.Fatal(err)
			}
			controlID := strings.TrimSpace(string(controlRaw))
			if !dockerFullID.MatchString(controlID) {
				t.Fatal("invalid control network ID")
			}
			t.Cleanup(func() {
				c, stop := context.WithTimeout(context.Background(), 30*time.Second)
				defer stop()
				n, err := inspectNetwork(c, controlID, false)
				if err != nil || len(n.Containers) != 0 {
					t.Error("unknown/nonempty control network retained", controlID, err)
					return
				}
				if _, err = owner.command(c, "network", "rm", controlID); err != nil {
					t.Error(err)
				}
			})
			create := func(image, service string, extra []string, args []string) string {
				t.Helper()
				creationNetwork := network
				if service == "clock-relay" {
					creationNetwork = controlNetwork
				}
				a := []string{"container", "create", "--platform", "linux/amd64", "--restart", "no", "--log-driver", "json-file", "--cpus", "1", "--memory", "512m", "--pids-limit", "128", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--network", creationNetwork, "--network-alias", service, "--label", "com.docker.compose.project=" + project, "--label", "com.docker.compose.service=" + service, "--label", "com.docker.compose.oneoff=False", "--label", "io.arr.run-id=" + runID, "--label", "io.arr.role=" + service}
				a = append(a, extra...)
				a = append(a, image)
				a = append(a, args...)
				data, err := owner.command(ctx, a...)
				if err != nil {
					t.Fatal(err)
				}
				id := strings.TrimSpace(string(data))
				if !dockerFullID.MatchString(id) {
					t.Fatal("invalid owned container ID")
				}
				return id
			}
			helperArgs := []string{"--run-id=" + runID, "--max-duration=90s"}
			if mono {
				helperArgs = append(helperArgs, "--clock-source="+monotonicProducerSource)
			}
			helperID := create(runtimeImage, "clock-relay", []string{"--entrypoint", "/clock-relay", "--publish", "127.0.0.1::9083", "--mount", "type=bind,source=" + binary + ",target=/clock-relay,readonly", "--env", "ARR_CLOCK_TOKEN=" + token}, helperArgs)
			helperGeneration := ""
			inspectHelper := func(c context.Context) (dockerInspection, error) {
				if err := owner.verifyDaemon(c); err != nil {
					return dockerInspection{}, err
				}
				s, err := owner.inspect(c, &ownedDockerTarget{binding: DockerBinding{ContainerID: helperID, AdminPort: 9083}})
				if err != nil {
					return s, err
				}
				if s.ID != helperID || s.Project != project || s.RunID != runID || s.Service != "clock-relay" || s.Role != "clock-relay" || s.ImageID != runtimeID || strings.ToLower(s.Oneoff) != "false" || s.RestartPolicy != "no" || s.RestartCount != 0 || s.Paused || s.Restarting || helperGeneration != "" && s.StartedUTC != helperGeneration {
					return s, ErrDockerOwnership
				}
				return s, nil
			}
			t.Cleanup(func() {
				c, stop := context.WithTimeout(context.Background(), 30*time.Second)
				defer stop()
				s, err := inspectHelper(c)
				if err != nil {
					t.Error("unknown helper retained", err)
					return
				}
				if s.Running {
					if _, err = owner.command(c, "container", "stop", "--timeout", "2", helperID); err != nil {
						t.Error(err)
						return
					}
					s, err = inspectHelper(c)
				}
				if err != nil || s.Running {
					t.Error("helper exit unverified", err)
					return
				}
				if _, err = owner.command(c, "container", "rm", helperID); err != nil {
					t.Error(err)
				}
			})
			before, err := inspectHelper(ctx)
			if err != nil || before.Status != "created" || before.StartedUTC != "0001-01-01T00:00:00Z" {
				t.Fatal(before, err)
			}
			if _, err = owner.command(ctx, "container", "start", helperID); err != nil {
				t.Fatal(err)
			}
			started, err := inspectHelper(ctx)
			if err != nil || !started.Running || len(started.AdminBindings) != 1 || started.AdminBindings[0].HostIP != "127.0.0.1" {
				t.Fatal(started, err)
			}
			helperGeneration = started.StartedUTC
			if _, err = owner.command(ctx, "network", "connect", "--alias", "clock-relay", networkID, helperID); err != nil {
				t.Fatal(err)
			}
			origin := "http://" + net.JoinHostPort("127.0.0.1", started.AdminBindings[0].HostPort)
			readyClient := &http.Client{Timeout: time.Second, Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
			defer readyClient.CloseIdleConnections()
			deadline := time.Now().Add(5 * time.Second)
			for {
				req, _ := http.NewRequestWithContext(ctx, http.MethodGet, origin+"/relay/v1/ready", nil)
				req.Header.Set("Authorization", "Bearer "+token)
				res, err := readyClient.Do(req)
				ready := false
				if err == nil {
					body, e := io.ReadAll(io.LimitReader(res.Body, 4097))
					res.Body.Close()
					var m map[string]any
					ready = e == nil && res.StatusCode == 200 && json.Unmarshal(body, &m) == nil && m["run_id"] == runID && m["ready"] == true
					if mono {
						ready = ready && len(m) == 5 && m["clock_source"] == monotonicProducerSource
					} else {
						ready = ready && len(m) == 4
					}
				}
				if ready {
					break
				}
				if time.Now().After(deadline) {
					t.Fatal("owned helper readiness failed", err)
				}
				time.Sleep(20 * time.Millisecond)
			}
			producerToken := token
			if mode == "setup-fail" {
				producerToken = strings.Repeat("f", 64)
				if producerToken == token {
					producerToken = strings.Repeat("e", 64)
				}
			}
			endpoint := "http://clock-relay:9082/clock/v1/probe"
			args := generatorArgs()
			if mono {
				endpoint = "http://clock-relay:9082/clock/v1/monotonic-probe"
				args = monotonicGeneratorArgs()
				if err := reference.Check(); err != nil {
					t.Fatal(err)
				}
			}
			extra := []string{"--mount", "type=bind,source=" + loadDir + ",target=/work/load,readonly", "--mount", "type=bind,source=" + inputs + ",target=/data,readonly", "--env", "ARR_LOAD_PLAN=/data/load-plan.json", "--env", "ARR_CLOCK_ENDPOINT=" + endpoint, "--env", "ARR_CLOCK_TOKEN=" + producerToken}
			if mono {
				extra = append(extra, "--entrypoint", "/arr-k6", "--mount", "type=bind,source="+reference.Path+",target=/arr-k6,readonly", "--env", "ARR_MONOTONIC_BOUND=1")
			}
			generatorID := create(k6Image, "generator", extra, args)
			if mono {
				mountsRaw, err := owner.command(ctx, "container", "inspect", "--format", "{{json .Mounts}}", generatorID)
				if err != nil {
					t.Fatal(err)
				}
				var mounts []struct {
					Type        string
					Source      string
					Destination string
					RW          bool
				}
				if json.Unmarshal(mountsRaw, &mounts) != nil {
					t.Fatal("mount observation")
				}
				found := false
				for _, m := range mounts {
					if m.Destination == "/arr-k6" {
						if found || m.Type != "bind" || m.RW || m.Source == "" {
							t.Fatal("SDK mount mismatch")
						}
						found = true
						write("sdk-mount.json", map[string]any{"type": m.Type, "observed_source": m.Source, "destination": m.Destination, "read_only": !m.RW, "source_verified": false})
					}
				}
				if !found {
					t.Fatal("SDK mount missing")
				}
				write("producer-reference.json", reference)
			}
			n, err := inspectNetwork(ctx, networkID, true)
			if err != nil || len(n.Containers) != 1 || n.Containers[helperID] == nil {
				t.Fatal("private clock network ownership", err)
			}
			configured, err := owner.jsonString(ctx, "container", "inspect", "--format", "{{json .HostConfig.NetworkMode}}", generatorID)
			if err != nil || configured != network {
				t.Fatal("generator private network configuration", err)
			}
			controlEvidence, err := inspectNetwork(ctx, controlID, false)
			if err != nil || len(controlEvidence.Containers) != 1 || controlEvidence.Containers[helperID] == nil {
				t.Fatal("private control network ownership", err)
			}
			write("control-network.json", controlEvidence)
			o := DockerProducerOptions{Context: owner.context, Project: project, RunID: runID, ContainerID: generatorID, ImageID: k6ID, CommandTimeout: 5 * time.Second, MaxStdoutBytes: 4 << 20}
			if mono {
				o.ClockSource = monotonicProducerSource
			}
			probeOwner := &DockerProducer{owner: owner, opts: o}
			t.Cleanup(func() {
				c, stop := context.WithTimeout(context.Background(), 30*time.Second)
				defer stop()
				s, err := probeOwner.snapshot(c)
				if err != nil || s.Inspection.Container.Running {
					t.Error("unknown generator retained", err)
					return
				}
				if _, err = owner.command(c, "container", "rm", generatorID); err != nil {
					t.Error(err)
				}
			})
			open := func(name string) *os.File {
				t.Helper()
				f, err := os.OpenFile(filepath.Join(dir, name), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
				if err != nil {
					t.Fatal(err)
				}
				t.Cleanup(func() {
					if err := f.Close(); err != nil {
						t.Error(err)
					}
				})
				return f
			}
			out, stderr, records, states := open("stdout.log"), open("stderr.log"), open("records.jsonl"), open("states.jsonl")
			o.Stdout, o.Stderr = out, stderr
			clients, summaries := 0, 0
			o.Record = func(r ProducerRecord) error {
				if r.Kind == "client" {
					clients++
				}
				if r.Kind == "summary" || r.Kind == "monotonic_summary" {
					summaries++
				}
				return json.NewEncoder(records).Encode(struct {
					Kind    string          `json:"kind"`
					Payload json.RawMessage `json:"payload"`
				}{r.Kind, r.Payload})
			}
			o.RecordState = func(s DockerGeneratorSnapshot) error {
				if s.Inspection.Container.Status != "created" {
					probeOwner.generation = s.Inspection.Container.StartedUTC
				}
				return json.NewEncoder(states).Encode(s)
			}
			launch := time.Now()
			var clock *ProducerClock
			if mono {
				clock, err = NewMonotonicProducerClock(runID, launch)
			} else {
				clock, err = NewProducerClock(runID, launch)
			}
			if err != nil {
				t.Fatal(err)
			}
			forwardContext, stopForward := context.WithCancel(ctx)
			defer stopForward()
			forwardDone := make(chan error, 1)
			go func() { forwardDone <- RunClockForwarder(forwardContext, origin, runID, token, clock) }()
			producer, err := StartDockerProducer(ctx, o)
			if err != nil {
				stopForward()
				<-forwardDone
				t.Fatal(err)
			}
			defer producer.Close()
			n, err = inspectNetwork(ctx, networkID, true)
			if err != nil || n.Containers[helperID] == nil || len(n.Containers) > 2 {
				t.Fatal("clock network changed", err)
			}
			if mode == "complete" && n.Containers[generatorID] == nil {
				t.Fatal("live generator not on clock network")
			}
			for member := range n.Containers {
				if member != helperID && member != generatorID {
					t.Fatal("foreign clock network member")
				}
			}
			write("network.json", n)
			var probeCount int
			if mode == "complete" {
				if mono {
					source, err := producer.AwaitMonotonicAnchor(ctx)
					if err != nil {
						stopForward()
						<-forwardDone
						t.Fatal(err)
					}
					if err := <-forwardDone; err != nil {
						t.Fatal(err)
					}
					binding, err := clock.BindMonotonic(source.Source, source.Receipt, 0)
					if err != nil || len(binding.HostProbes) != 3 || binding.ClockErrorBoundNS != nil || binding.H1Eligible || binding.H2Eligible {
						t.Fatal(binding, err)
					}
					probeCount = len(binding.HostProbes)
					write("producer-binding.json", binding)
				} else {
					source, err := producer.AwaitAnchor(ctx)
					if err != nil {
						stopForward()
						<-forwardDone
						t.Fatal(err)
					}
					if err := <-forwardDone; err != nil {
						t.Fatal(err)
					}
					binding, err := clock.Bind(source.Source, source.Receipt, 0)
					if err != nil || len(binding.HostProbes) != 3 || binding.ClockErrorBoundNS != nil || binding.H1Eligible || binding.H2Eligible {
						t.Fatal(binding, err)
					}
					probeCount = len(binding.HostProbes)
					write("producer-binding.json", binding)
				}
				if err := producer.Wait(ctx); err != nil {
					t.Fatal(err)
				}
				if clients < 50 || summaries != 1 {
					t.Fatal(clients, summaries)
				}
			} else {
				if err = producer.Wait(ctx); err == nil {
					t.Fatal("failed setup succeeded")
				}
				stopForward()
				if err = <-forwardDone; !errors.Is(err, ErrClockRelay) {
					t.Fatal(err)
				}
				if clients != 0 || summaries != 0 {
					t.Fatal("failed setup admitted workload", clients, summaries)
				}
			}
			for _, f := range []*os.File{out, stderr, records, states} {
				if err = f.Sync(); err != nil {
					t.Fatal(err)
				}
			}
			if _, err = owner.command(ctx, "container", "stop", "--timeout", "2", helperID); err != nil {
				t.Fatal(err)
			}
			finished, err := inspectHelper(ctx)
			if err != nil || finished.Running || finished.Status != "exited" {
				t.Fatal("helper shutdown not joined", err)
			}
			write("helper-states.json", []dockerInspection{before, started, finished})
			kind := "docker_clock_functional_fixture"
			source := "legacy"
			if mono {
				kind = "docker_monotonic_clock_functional_fixture"
				source = monotonicProducerSource
				if err := reference.Check(); err != nil {
					t.Fatal(err)
				}
			}
			fixture := map[string]any{"schema_version": 1, "protocol_version": 2, "kind": kind, "mode": mode, "project": project, "run_id": runID, "container_id": generatorID, "helper_id": helperID, "network_id": networkID, "control_network_id": controlID, "image_id": k6ID, "image_reference": k6Image, "client_count": clients, "summary_count": summaries, "reader_joined": true, "forwarder_joined": true, "research_results": false, "h1_eligible": false, "h2_eligible": false, "measurement_completion_verified": false}
			if mono {
				fixture["clock_source"] = source
				fixture["source_verified"] = false
				fixture["accuracy_verified"] = false
			}
			write("fixture.json", fixture)
			// Raw/diagnostic whitelist must never contain either runtime credential.
			for _, name := range []string{"stdout.log", "stderr.log", "states.jsonl", "records.jsonl", "helper-states.json", "network.json", "control-network.json", "fixture.json"} {
				b, err := os.ReadFile(filepath.Join(dir, name))
				if err != nil || strings.Contains(string(b), token) || strings.Contains(string(b), producerToken) {
					t.Fatal("credential exposure or unreadable artifact", name, err)
				}
			}
			t.Log(mode, "actual clients", clients, "summaries", summaries, "probes", probeCount)
		})
	}
}
