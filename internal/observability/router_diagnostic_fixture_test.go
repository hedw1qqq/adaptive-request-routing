package observability

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/health"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

// Fixed receipts test serialization and recording, not policy performance.
func TestRouterDiagnosticFixtureExport(t *testing.T) {
	var raw, traces, healthRaw bytes.Buffer
	start := time.Unix(1700000000, 0)
	recorder, err := NewRecorder(RecorderConfig{RunID: "synthetic_router_diagnostics", StartedAt: start,
		FeedbackPenalty: 2 * time.Second, BufferCapacity: 16, ObservationSeed: 7, TraceFraction: 1}, &raw, &traces, &healthRaw)
	if err != nil {
		t.Fatal(err)
	}
	for i, request := range []string{"r0", "r1", "r2"} {
		winner, other := routing.ReplicaID("a"), routing.ReplicaID("b")
		if i == 2 {
			winner, other = other, winner
		}
		actual := routing.Candidate{ReplicaID: winner, ScoreSeconds: .01, HypotheticalScoreSeconds: .01, FastSeconds: .01, SlowSeconds: .01}
		alternative := routing.Candidate{ReplicaID: other, ScoreSeconds: .04, HypotheticalScoreSeconds: .04, FastSeconds: .04, SlowSeconds: .04}
		hypothetical := winner
		if i > 0 {
			actual.Inflight, actual.OldestAge = 1, 60*time.Millisecond
			actual.ScoreSeconds, actual.HypotheticalScoreSeconds = .02, .06
			hypothetical = other
		}
		d := routing.Decision{Sequence: uint64(i), At: start.Add(time.Duration(i)*time.Second + 20*time.Millisecond),
			ReplicaID: winner, PolicyID: routing.P2CDAE, Variant: routing.NoAge, Reason: routing.PolicySelection,
			InflightBefore: actual.Inflight, ScoreKnown: true, ScoreSeconds: actual.ScoreSeconds,
			Candidates: [2]routing.Candidate{actual, alternative}, CandidateCount: 2, HypotheticalWinner: hypothetical,
			AgeActive: i > 0, AgeChangesWinner: i > 0}
		recorder.Record(router.Terminal{RunID: "synthetic_router_diagnostics", RequestID: request,
			ReplicaID: winner, Reserved: true, Decision: d, Outcome: routing.Outcome{Attempted: true, Kind: routing.Success},
			Completion: routing.Completion{Eligible: true, FeedbackDuration: 10 * time.Millisecond},
			StartedAt:  d.At, TerminalAt: d.At.Add(10 * time.Millisecond), UpstreamDuration: time.Millisecond})
	}
	// Keep both candidates UP until every fixed pair decision has completed.
	recorder.RecordHealth(health.Transition{ID: "a", Available: false, Epoch: 1, At: start.Add(2100 * time.Millisecond)})
	recorder.RecordHealth(health.Transition{ID: "a", Available: true, Epoch: 2, At: start.Add(4100 * time.Millisecond)})
	if err = recorder.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	first, ok := recorder.FirstAgeChange()
	if !ok || first != 1020*time.Millisecond || recorder.Recorded() != 3 || recorder.AgeActive() != 2 || recorder.AgeChangesWinner() != 2 || recorder.Dropped() != 0 {
		t.Fatal("invalid fixed recorder fixture", first, ok)
	}
	if directory := os.Getenv("ARR_ROUTER_DIAGNOSTIC_FIXTURE_DIR"); directory != "" {
		if err = os.Mkdir(directory, 0700); err != nil {
			t.Fatal(err)
		}
		for name, data := range map[string][]byte{"router.jsonl": raw.Bytes(), "traces.jsonl": traces.Bytes(), "health.jsonl": healthRaw.Bytes()} {
			file, err := os.OpenFile(filepath.Join(directory, name), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
			if err != nil {
				t.Fatal(err)
			}
			_, writeErr := file.Write(data)
			closeErr := file.Close()
			if writeErr != nil || closeErr != nil {
				t.Fatal(writeErr, closeErr)
			}
		}
	}
}
