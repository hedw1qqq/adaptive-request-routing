package experiment

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

type liveDockerInput struct {
	SchemaVersion    int           `json:"schema_version"`
	ProtocolVersion  int           `json:"protocol_version"`
	SyntheticFixture bool          `json:"synthetic_fixture"`
	ResearchResults  bool          `json:"research_results"`
	Docker           DockerOptions `json:"docker"`
}

func (liveDockerInput) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "synthetic_fixture", "research_results", "docker"}
}

// This test runs only against an explicitly prepared fresh functional Compose
// fixture. No workload is in flight during stop/start; it is not an E06b study.
func TestOwnedDockerLive(t *testing.T) {
	path := os.Getenv("ARR_DOCKER_BINDING_FILE")
	if path == "" {
		t.Skip("requires owned synthetic Compose fixture")
	}
	inputFile, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	info, err := inputFile.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() > 16<<10 {
		_ = inputFile.Close()
		t.Fatal("regular bounded fixture input required", err)
	}
	data, err := io.ReadAll(io.LimitReader(inputFile, (16<<10)+1))
	_ = inputFile.Close()
	if err != nil || len(data) > 16<<10 {
		t.Fatal("bounded fixture input required", err)
	}
	var input liveDockerInput
	if err := contracts.DecodeStrict(data, &input); err != nil {
		t.Fatal(err)
	}
	dir := filepath.Dir(path)
	token := strings.TrimPrefix(input.Docker.Project, "arr-functional-")
	if input.SchemaVersion != 1 || input.ProtocolVersion != 2 || !input.SyntheticFixture || input.ResearchResults || !strings.HasPrefix(input.Docker.Project, "arr-functional-") || input.Docker.RunID != "functional_"+token || filepath.Base(dir) != input.Docker.Project || len(input.Docker.Bindings) != 4 {
		t.Fatal("not an owned functional fixture")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	p, err := NewOwnedDocker(ctx, input.Docker)
	if err != nil {
		t.Fatal(err)
	}
	before, err := p.Snapshot(ctx, "replica-4")
	if err != nil {
		t.Fatal(err)
	}
	var bootAdmin string
	for _, b := range input.Docker.Bindings {
		if b.Target == "replica-4" {
			bootAdmin = b.AdminOrigin
		}
	}
	bootClient := &http.Client{Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true}, Timeout: time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	defer bootClient.CloseIdleConnections()
	readBoot := func() replica.Lifecycle {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, bootAdmin+"/admin/v1/boot", nil)
		response, err := bootClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		raw, err := io.ReadAll(io.LimitReader(response.Body, 4097))
		var b replica.Lifecycle
		if response.StatusCode != 200 || err != nil || len(raw) > 4096 || contracts.DecodeStrict(raw, &b) != nil || b.Validate() != nil || b.Phase != "boot" || b.RunID != input.Docker.RunID || b.ReplicaID != "replica-4" {
			t.Fatal("invalid owned boot reply", response.StatusCode, b)
		}
		return b
	}
	bootBefore := readBoot()
	timelinePath := filepath.Join(dir, "control-timeline.jsonl")
	f, err := os.OpenFile(timelinePath, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	encoder := json.NewEncoder(f)
	var snapshots []DockerSnapshot
	var targets []AdminTarget
	for _, b := range input.Docker.Bindings {
		targets = append(targets, AdminTarget{ID: b.Target, Origin: b.AdminOrigin})
	}
	c, err := NewController(input.Docker.RunID, targets, ControlOptions{Timeout: 5 * time.Second, ProcessTimeout: 40 * time.Second, Processes: p, Record: func(e TimelineEvent) error {
		if err := e.Validate(); err != nil {
			return err
		}
		if err := encoder.Encode(e); err != nil {
			return err
		}
		if e.Outcome == "applied" && (e.Action == "stop" || e.Action == "start") {
			s, err := p.Snapshot(ctx, e.Target)
			if err != nil {
				return err
			}
			snapshots = append(snapshots, s)
			if s.Running != (e.Action == "start") {
				t.Error("actual process state disagrees with ACK")
			}
		}
		return nil
	}})
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{
		{OffsetS: 0, EventID: "synthetic-degrade", Type: "state", ReplicaIDs: []string{"replica-4"}, State: &FaultState{ServiceMultiplier: 2, Available: true}},
		{OffsetS: .050, EventID: "synthetic-recover", Type: "state", ReplicaIDs: []string{"replica-4"}, State: &FaultState{ServiceMultiplier: 1, Available: true}},
		{OffsetS: .100, EventID: "synthetic-stop", Type: "stop", ReplicaIDs: []string{"replica-4"}},
		{OffsetS: .200, EventID: "synthetic-start", Type: "start", ReplicaIDs: []string{"replica-4"}},
	}
	initial, err := c.Initialize(ctx, cfg)
	if err != nil || len(initial) != 4 {
		t.Fatal("real initial ACK", err)
	}
	rows, err := c.RunEvents(ctx, TimeAnchor{Origin: time.Now()})
	if err != nil || len(rows) != 4 {
		t.Fatal("real control timeline", err)
	}
	for _, row := range rows {
		if row.Outcome != "applied" || row.AnchorUncertaintyNS != nil {
			t.Fatal("unexpected eligibility/application", row)
		}
	}
	if len(snapshots) != 2 || snapshots[0].Running || !snapshots[1].Running || snapshots[1].ID != before.ID || snapshots[1].StartedUTC == before.StartedUTC {
		t.Fatal("restart identity/generation not verified", snapshots)
	}
	// Readiness is tested independently after Start; ProcessControl does not claim it.
	var admin string
	for _, b := range input.Docker.Bindings {
		if b.Target == "replica-4" {
			admin = b.AdminOrigin
		}
	}
	client := &http.Client{Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true}, Timeout: time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	defer client.CloseIdleConnections()
	ready := false
	for attempts := 0; attempts < 30; attempts++ {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, admin+"/readyz", nil)
		response, err := client.Do(req)
		if err == nil {
			_ = response.Body.Close()
			if response.StatusCode == 200 {
				ready = true
				break
			}
		}
		select {
		case <-ctx.Done():
			t.Fatal(ctx.Err())
		case <-time.After(100 * time.Millisecond):
		}
	}
	if !ready {
		t.Fatal("new process readiness not verified")
	}
	bootAfter := readBoot()
	if bootAfter.BootID == bootBefore.BootID {
		t.Fatal("restart reused raw boot identity")
	}
	if err := f.Sync(); err != nil {
		t.Fatal(err)
	}
	report := struct {
		SchemaVersion     int                 `json:"schema_version"`
		ProtocolVersion   int                 `json:"protocol_version"`
		Kind              string              `json:"kind"`
		ResearchResults   bool                `json:"research_results"`
		H1Eligible        bool                `json:"h1_eligible"`
		H2Eligible        bool                `json:"h2_eligible"`
		Before            DockerSnapshot      `json:"before"`
		Transitions       []DockerSnapshot    `json:"transitions"`
		ReadinessVerified bool                `json:"readiness_verified"`
		Boots             []replica.Lifecycle `json:"boots"`
		CommandTimeoutNS  int64               `json:"command_timeout_ns"`
		ProcessTimeoutNS  int64               `json:"process_timeout_ns"`
	}{SchemaVersion: 1, ProtocolVersion: 2, Kind: "synthetic_owned_process_fixture", Before: before, Transitions: snapshots, ReadinessVerified: true, Boots: []replica.Lifecycle{bootBefore, bootAfter}, CommandTimeoutNS: int64(input.Docker.CommandTimeout), ProcessTimeoutNS: int64(c.options.ProcessTimeout)}
	r, err := os.OpenFile(filepath.Join(dir, "control-process-report.json"), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.NewEncoder(r).Encode(report); err != nil {
		_ = r.Close()
		t.Fatal(err)
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	t.Log("real owned stop/start, generation and readiness verified; 8 timeline rows; research_results=false, h1_eligible=false, h2_eligible=false")
}
