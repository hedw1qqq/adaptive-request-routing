package experiment

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

func TestComposeStudyPause(t *testing.T) {
	cfg, o := deploymentFixture(t)
	cfg.Events = []ConfigEvent{}
	o.StudyCPause = true
	d, err := BuildComposeDeployment(cfg, "study", o)
	if err != nil {
		t.Fatal(err)
	}
	var spec struct {
		Services map[string]struct{ Command []any }
	}
	if err := json.Unmarshal(d.JSON, &spec); err != nil {
		t.Fatal(err)
	}
	for id, s := range spec.Services {
		if containsCommand(s.Command, "--research-pause") != (id == "replica-4") {
			t.Fatal(id)
		}
	}
	cfg.Events = []ConfigEvent{{Type: "state"}}
	if _, err := BuildComposeDeployment(cfg, "study", o); err == nil {
		t.Fatal("mixed control")
	}
}

func TestStudyPausePhase(t *testing.T) {
	p, err := replica.New(replica.Config{ID: "replica-4", RunID: "study", Workers: 1, QueueCapacity: 2, FaultSeed: 7, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: 10 * time.Millisecond, Short: 10 * time.Millisecond, Long: 10 * time.Millisecond, ResponseBytes: 256}}, replica.Options{ResearchPause: true})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	srv := httptest.NewServer(replica.AdminHandler(p))
	defer srv.Close()
	ctrl, err := NewController("study", []AdminTarget{{ID: "replica-4", Origin: srv.URL}}, ControlOptions{Timeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	defer ctrl.Close()
	a, err := newRunArtifacts(t.TempDir()+"/out", 1<<20)
	if err != nil {
		t.Fatal(err)
	}
	a.allowed["service-control.jsonl"] = true
	if err := nativeBootChecks(context.Background(), ctrl, a); err != nil {
		t.Fatal(err)
	}
	origin := time.Now().Add(-60 * time.Second)
	phase := runPhaseResult{anchor: TimeAnchor{Origin: origin}, width: 500}
	boot := ctrl.studyBoot
	ctrl.studyBoot = "restarted"
	if err := ctrl.studyPause(context.Background(), phase, a); err == nil {
		t.Fatal("accepted boot change")
	}
	ctrl.studyBoot = boot
	cancelled, stop := context.WithCancel(context.Background())
	stop()
	if err := ctrl.studyPause(cancelled, phase, a); err == nil {
		t.Fatal("ignored producer cancellation")
	}
	if err := ctrl.studyPause(context.Background(), phase, a); err != nil {
		t.Fatal(err)
	}
	hashes, err := a.closePayloads()
	if err != nil || hashes["service-control.jsonl"] == "" {
		t.Fatal(hashes, err)
	}
}
