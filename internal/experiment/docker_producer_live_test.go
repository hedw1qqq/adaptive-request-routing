package experiment

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Opt-in, isolated transport-error traffic. This exercises the actual pinned
// k6/Docker stream, not router latency, clock precision or research hypotheses.
func TestDockerProducerLive(t *testing.T) {
	root := os.Getenv("ARR_DOCKER_PRODUCER_FIXTURE_DIR")
	if root == "" {
		t.Skip("requires explicit owned Docker producer fixture directory")
	}
	root, err := filepath.Abs(root)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.MkdirAll(root, 0755); err != nil {
		t.Fatal(err)
	}
	path, err := exec.LookPath("docker")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	current, err := executeDocker(ctx, path, []string{"context", "show"})
	if err != nil {
		t.Fatal(err)
	}
	contextName := strings.TrimSpace(string(current))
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
	image := lock.Images["k6"].Reference
	if !strings.HasPrefix(image, "grafana/k6@sha256:") {
		t.Fatal("missing pinned k6 image")
	}
	invoke := func(c context.Context, args []string) ([]byte, error) { return executeDocker(c, path, args) }
	base := &OwnedDocker{context: contextName, timeout: 5 * time.Second, invoke: invoke}
	imageID, err := base.jsonString(ctx, "image", "inspect", "--format", "{{json .Id}}", image)
	if err != nil {
		t.Fatal("pinned k6 image must be pulled before fixture", err)
	}
	loadDir, err := filepath.Abs(filepath.Join("..", "..", "load"))
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"complete", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			var nonce [6]byte
			if _, err := rand.Read(nonce[:]); err != nil {
				t.Fatal(err)
			}
			token := hex.EncodeToString(nonce[:])
			project, runID := "arr-functional-"+token, "functional_"+token
			dir := filepath.Join(root, mode)
			if err := os.Mkdir(dir, 0755); err != nil {
				t.Fatal("fresh output required", err)
			}
			inputs := filepath.Join(dir, "inputs")
			if err := os.Mkdir(inputs, 0755); err != nil {
				t.Fatal(err)
			}
			seconds := 3
			if mode == "cancel" {
				seconds = 20
			}
			plan := map[string]any{"schema_version": 1, "protocol_version": 2, "run_id": runID, "endpoint": "http://127.0.0.1:1/v1/work", "workload_seed": "42", "profile": "delay", "response_bytes": 256, "long_fraction": 0, "index_offset": 0, "start_rate_rps": 30, "stages": []map[string]int{{"duration_ms": seconds * 1000, "target_rate_rps": 30}}, "preallocated_vus": 4, "max_vus": 4, "client_deadline_ms": 100, "graceful_stop_ms": 1000}
			write := func(name string, v any) {
				t.Helper()
				b, err := json.Marshal(v)
				if err != nil {
					t.Fatal(err)
				}
				if err = os.WriteFile(filepath.Join(inputs, name), b, 0644); err != nil {
					t.Fatal(err)
				}
			}
			write("load-plan.json", plan)
			write("k6-config.json", map[string]any{})
			create := []string{"container", "create", "--platform", "linux/amd64", "--restart", "no", "--log-driver", "json-file", "--network", "none", "--cpus", "1", "--memory", "512m", "--pids-limit", "128", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
				"--label", "com.docker.compose.project=" + project, "--label", "com.docker.compose.service=generator", "--label", "com.docker.compose.oneoff=False", "--label", "io.arr.run-id=" + runID, "--label", "io.arr.role=generator",
				"--mount", "type=bind,source=" + loadDir + ",target=/work/load,readonly", "--mount", "type=bind,source=" + inputs + ",target=/data,readonly", "--env", "ARR_LOAD_PLAN=/data/load-plan.json", image}
			create = append(create, generatorArgs()...)
			// Fixture preparation may include a cold filesystem/daemon path. This
			// is separate from the producer's unchanged five-second control bound.
			createOwner := *base
			createOwner.timeout = 30 * time.Second
			data, err := createOwner.command(ctx, create...)
			if err != nil {
				t.Fatal(err)
			}
			id := strings.TrimSpace(string(data))
			if !dockerFullID.MatchString(id) {
				t.Fatal("invalid created ID")
			}
			o := DockerProducerOptions{Context: contextName, Project: project, RunID: runID, ContainerID: id, ImageID: imageID, CommandTimeout: 5 * time.Second, MaxStdoutBytes: 4 << 20}
			endpoint, daemon, err := base.fingerprint(ctx)
			if err != nil {
				t.Fatal(err)
			}
			probe := &DockerProducer{owner: &OwnedDocker{context: contextName, project: project, runID: runID, timeout: 5 * time.Second, invoke: invoke, endpoint: endpoint, daemonID: daemon}, opts: o}
			// No prune/forced deletion. Failed unknown/running targets are retained.
			t.Cleanup(func() {
				clean, stop := context.WithTimeout(context.Background(), 30*time.Second)
				defer stop()
				s, err := probe.snapshot(clean)
				if err != nil || s.Inspection.Container.Running {
					t.Error("owned cleanup not established; retained", id, err)
					return
				}
				if _, err = probe.owner.command(clean, "container", "rm", id); err != nil {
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
			clientCount, summaryCount := 0, 0
			o.Record = func(r ProducerRecord) error {
				if r.Kind == "client" {
					clientCount++
				}
				if r.Kind == "summary" {
					summaryCount++
				}
				return json.NewEncoder(records).Encode(struct {
					Kind    string          `json:"kind"`
					Payload json.RawMessage `json:"payload"`
				}{r.Kind, r.Payload})
			}
			o.RecordState = func(s DockerGeneratorSnapshot) error {
				if s.Inspection.Container.Status != "created" {
					probe.generation = s.Inspection.Container.StartedUTC
				}
				if err := json.NewEncoder(states).Encode(s); err != nil {
					return err
				}
				return states.Sync()
			}
			p, err := StartDockerProducer(ctx, o)
			if err != nil {
				t.Fatal(err)
			}
			defer p.Close()
			source, err := p.AwaitAnchor(ctx)
			if err != nil || source.Source.RunID != runID {
				t.Fatal("actual source missing", err)
			}
			if mode == "cancel" {
				if err = p.Close(); !errors.Is(err, context.Canceled) {
					t.Fatal(err)
				}
			} else if err = p.Wait(ctx); err != nil {
				t.Fatal(err)
			}
			if mode == "complete" && (clientCount < 50 || summaryCount != 1) {
				t.Fatal("real stream incomplete", clientCount, summaryCount)
			}
			if mode == "cancel" && summaryCount != 0 {
				t.Fatal("cancellation invented summary")
			}
			for _, f := range []*os.File{out, stderr, records, states} {
				if err := f.Sync(); err != nil {
					t.Fatal(err)
				}
			}
			proof := map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "docker_producer_functional_fixture", "mode": mode, "project": project, "run_id": runID, "container_id": id, "image_reference": image, "image_id": imageID, "client_count": clientCount, "summary_count": summaryCount, "reader_joined": true, "research_results": false, "h1_eligible": false, "h2_eligible": false, "measurement_completion_verified": false}
			receipt := open("fixture.json")
			if err = json.NewEncoder(receipt).Encode(proof); err != nil {
				t.Fatal(err)
			}
			if err = receipt.Sync(); err != nil {
				t.Fatal(err)
			}
			t.Log(mode, "actual clients", clientCount, "summaries", summaryCount, "owned container", id)
		})
	}
}
