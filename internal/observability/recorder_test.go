package observability

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/health"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestRecorderKnownCountAndCanonicalTrace(t *testing.T) {
	var raw, traces bytes.Buffer
	start := time.Now()
	recorder, err := NewRecorder(RecorderConfig{RunID: "synthetic_test_fixture", StartedAt: start, FeedbackPenalty: 2 * time.Second, BufferCapacity: 16, ObservationSeed: 7, TraceFraction: 1}, &raw, &traces)
	if err != nil {
		t.Fatal(err)
	}
	policyConfig := routing.DefaultConfig(routing.P2CDAE)
	policyConfig.DAE.Epsilon = 0
	b, err := routing.New(policyConfig, []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}}, routing.Options{RoutingSeed: 42})
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 3; i++ {
		lease, err := b.Pick()
		if err != nil {
			t.Fatal(err)
		}
		completion, err := b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success})
		if err != nil {
			t.Fatal(err)
		}
		recorder.Record(router.Terminal{RunID: "synthetic_test_fixture", RequestID: "fixture:request", ReplicaID: lease.ReplicaID(), Outcome: routing.Outcome{Attempted: true, Kind: routing.Success}, Completion: completion, Status: 200, Reserved: true, Decision: lease.Decision(), StartedAt: start, TerminalAt: time.Now(), UpstreamDuration: time.Millisecond})
	}
	if err = b.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if err = recorder.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if recorder.Recorded() != 3 || recorder.Dropped() != 0 || recorder.Invalid() != 0 {
		t.Fatal("wrong observation counts")
	}
	var events []map[string]any
	decoder := json.NewDecoder(bytes.NewReader(raw.Bytes()))
	for decoder.More() {
		var event map[string]any
		if err = decoder.Decode(&event); err != nil {
			t.Fatal(err)
		}
		events = append(events, event)
	}
	if len(events) != 3 || events[0]["token_id"] != float64(0) || events[0]["outcome"] != "success" || events[0]["penalty_sample_ns"] != nil {
		t.Fatal(events)
	}
	// Exactly two candidate trace records for every pair decision; exploration
	// produces no pair trace. Force epsilon=0 in the fixture if needed below.
	if len(bytes.Split(bytes.TrimSpace(traces.Bytes()), []byte{'\n'})) != 3 {
		t.Fatal("missing traces", traces.String())
	}
	if exportDir := os.Getenv("ARR_T12_FIXTURE_EXPORT"); exportDir != "" {
		if err = os.MkdirAll(exportDir, 0700); err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(exportDir, "router.jsonl"), raw.Bytes(), 0600); err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(exportDir, "traces.jsonl"), traces.Bytes(), 0600); err != nil {
			t.Fatal(err)
		}
	}
}

func TestRecorderFailureIsCountedAndInvalidatesClose(t *testing.T) {
	var raw bytes.Buffer
	start := time.Now()
	recorder, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: start, FeedbackPenalty: time.Second, BufferCapacity: 4}, &raw, nil)
	if err != nil {
		t.Fatal(err)
	}
	recorder.Record(router.Terminal{RunID: "r", RequestID: "r:1", Outcome: routing.Outcome{Kind: routing.NotSent}, TerminalAt: start.Add(time.Millisecond), CompleteError: errors.New("fixture accounting failure")})
	if err = recorder.Close(context.Background()); err == nil || recorder.Invalid() != 1 {
		t.Fatal("invalid record accepted", err)
	}
	var event map[string]any
	if err = json.Unmarshal(bytes.TrimSpace(raw.Bytes()), &event); err != nil {
		t.Fatal(err)
	}
	if event["outcome"] != "internal_error" || event["estimator_eligible"] != false {
		t.Fatal(event)
	}
	for _, field := range []string{"reserve_offset_ns", "token_id", "replica_id", "epoch", "n_before", "score_seconds", "decision_wait_ns", "decision_compute_ns", "feedback_duration_ns", "upstream_duration_ns"} {
		value, present := event[field]
		if !present || value != nil {
			t.Fatalf("unreserved terminal %s must be explicit null: %v", field, event)
		}
	}
}

type blockedWriter struct {
	started, release chan struct{}
	once             sync.Once
}

func (w *blockedWriter) Write(data []byte) (int, error) {
	w.once.Do(func() { close(w.started) })
	<-w.release
	return len(data), nil
}

func TestRecorderBufferOverflowNeverBlocksAndInvalidatesClose(t *testing.T) {
	output := &blockedWriter{started: make(chan struct{}), release: make(chan struct{})}
	start := time.Now()
	recorder, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: start, FeedbackPenalty: time.Second, BufferCapacity: 1}, output, nil)
	if err != nil {
		t.Fatal(err)
	}
	e := router.Terminal{RunID: "r", RequestID: "r:1", Outcome: routing.Outcome{Kind: routing.NotSent}, TerminalAt: start.Add(time.Millisecond)}
	recorder.Record(e)
	select {
	case <-output.started:
	case <-time.After(time.Second):
		close(output.release)
		t.Fatal("writer not started")
	}
	done := make(chan struct{})
	go func() { recorder.Record(e); recorder.Record(e); close(done) }()
	select {
	case <-done:
	case <-time.After(time.Second):
		close(output.release)
		t.Fatal("hot path blocked on full writer")
	}
	close(output.release)
	if err = recorder.Close(context.Background()); err == nil || recorder.Dropped() != 1 || recorder.Recorded() != 3 {
		t.Fatal(err, recorder.Dropped(), recorder.Recorded())
	}
}

func TestTraceSamplingIsIndependentAndDeterministic(t *testing.T) {
	count := 0
	for sequence := uint64(0); sequence < 10000; sequence++ {
		a := sampleTrace(7, sequence, .01)
		if a != sampleTrace(7, sequence, .01) || sampleTrace(7, sequence, 0) || !sampleTrace(7, sequence, 1) {
			t.Fatal("sampling bounds/determinism")
		}
		if a {
			count++
		}
	}
	if count < 50 || count > 150 {
		t.Fatal("fixed-seed sampling regression", count)
	}
}

type modelClock struct{ nanos atomic.Int64 }

func (c *modelClock) Now() time.Time {
	return time.Unix(1700000000, 0).Add(time.Duration(c.nanos.Load()))
}

func TestHTTPLoggingAndTracesPreservePolicyTrajectory(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		t.Run(string(policy), func(t *testing.T) {
			clocks := [2]*modelClock{{}, {}}
			var balances [2]*routing.Balancer
			var handlers [2]*router.Router
			var raw, traces bytes.Buffer
			recorder, err := NewRecorder(RecorderConfig{RunID: "synthetic_test_fixture", StartedAt: clocks[1].Now(), FeedbackPenalty: 2 * time.Second, BufferCapacity: 128, ObservationSeed: 7, TraceFraction: 1}, &raw, &traces)
			if err != nil {
				t.Fatal(err)
			}
			for mode := 0; mode < 2; mode++ {
				clock := clocks[mode]
				replicas := []routing.Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}}
				config := routing.DefaultConfig(policy)
				switch policy {
				case routing.P2CEWMA:
					config.EWMA.Epsilon = 0
				case routing.P2CPeakEWMA:
					config.Peak.Epsilon = 0
				case routing.P2CDAE:
					config.DAE.Epsilon = 0
				}
				balances[mode], err = routing.New(config, replicas, routing.Options{Clock: clock, RoutingSeed: 42})
				if err != nil {
					t.Fatal(err)
				}
				endpoints := make([]router.Endpoint, 0, 2)
				for _, replica := range replicas {
					id := replica.ID
					server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
						var work contracts.WorkRequest
						if err := json.NewDecoder(r.Body).Decode(&work); err != nil {
							t.Error(err)
							w.WriteHeader(400)
							return
						}
						clock.nanos.Add(int64(10 * time.Millisecond))
						w.Header().Set("Content-Type", "application/json")
						if err := json.NewEncoder(w).Encode(contracts.WorkResponse{SchemaVersion: 1, RunID: work.RunID, RequestID: work.RequestID, ReplicaID: string(id), Result: strings.Repeat("x", 256)}); err != nil {
							t.Error(err)
						}
					}))
					t.Cleanup(server.Close)
					endpoints = append(endpoints, router.Endpoint{ID: id, URL: server.URL})
				}
				options := router.Options{}
				if mode == 1 {
					options.OnTerminal = recorder.Record
				}
				handlers[mode], err = router.New(router.Config{RunID: "synthetic_test_fixture", Endpoints: endpoints, Deadline: 2 * time.Second, DialTimeout: 200 * time.Millisecond, MaxInflight: 4096, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256}, balances[mode], options)
				if err != nil {
					t.Fatal(err)
				}
				t.Cleanup(handlers[mode].CloseIdleConnections)
			}
			for index := 0; index < 50; index++ {
				var chosen [2]string
				work := contracts.WorkRequest{SchemaVersion: 1, RunID: "synthetic_test_fixture", RequestID: fmt.Sprintf("fixture:%d", index), WorkIndex: uint64(index), WorkClass: "short"}
				body, err := json.Marshal(work)
				if err != nil {
					t.Fatal(err)
				}
				for mode := 0; mode < 2; mode++ {
					request := httptest.NewRequest("POST", "/v1/work", bytes.NewReader(body))
					request.Header.Set("Content-Type", "application/json")
					response := httptest.NewRecorder()
					handlers[mode].ServeHTTP(response, request)
					if response.Code != 200 {
						t.Fatal(response.Code, response.Body.String())
					}
					var reply contracts.WorkResponse
					if err = json.Unmarshal(response.Body.Bytes(), &reply); err != nil {
						t.Fatal(err)
					}
					chosen[mode] = reply.ReplicaID
				}
				if chosen[0] != chosen[1] || !reflect.DeepEqual(balances[0].Snapshot(), balances[1].Snapshot()) {
					t.Fatal("logging/trace changed trajectory", index, chosen)
				}
			}
			for _, b := range balances {
				if err = b.Close(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			if err = recorder.Close(context.Background()); err != nil {
				t.Fatal(err)
			}
			if recorder.Recorded() != 50 || len(bytes.Split(bytes.TrimSpace(traces.Bytes()), []byte{'\n'})) != 50 {
				t.Fatal("wrong raw/trace count")
			}
		})
	}
}

type failingWriter struct{}

func (failingWriter) Write([]byte) (int, error) { return 0, errors.New("synthetic disk failure") }
func TestRecorderWriteFailureAndFirstAgeOffset(t *testing.T) {
	start := time.Now()
	broken, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: start, FeedbackPenalty: time.Second, BufferCapacity: 4}, failingWriter{}, nil)
	if err != nil {
		t.Fatal(err)
	}
	broken.Record(router.Terminal{RunID: "r", RequestID: "r:1", Outcome: routing.Outcome{Kind: routing.NotSent}, TerminalAt: start.Add(time.Millisecond)})
	if err = broken.Close(context.Background()); err == nil || broken.WriteErrors() != 1 {
		t.Fatal(err, broken.WriteErrors())
	}
	var raw bytes.Buffer
	recorder, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: start, FeedbackPenalty: time.Second, BufferCapacity: 4}, &raw, nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := recorder.FirstAgeChange(); ok {
		t.Fatal("missing first time became zero observation")
	}
	for i, offset := range []time.Duration{5 * time.Millisecond, 3 * time.Millisecond, 0} {
		d := routing.Decision{At: start.Add(offset), Sequence: uint64(i), ReplicaID: "a", Reason: routing.PolicySelection, AgeActive: true, AgeChangesWinner: true}
		recorder.Record(router.Terminal{RunID: "r", RequestID: fmt.Sprintf("r:%d", i), ReplicaID: "a", Reserved: true, Decision: d, Outcome: routing.Outcome{Kind: routing.NotSent}, TerminalAt: start.Add(10 * time.Millisecond)})
	}
	if err = recorder.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	first, ok := recorder.FirstAgeChange()
	if !ok || first != 0 || recorder.AgeActive() != 3 || recorder.AgeChangesWinner() != 3 {
		t.Fatal(first, ok, recorder.AgeActive(), recorder.AgeChangesWinner())
	}
}

func TestHealthTransitionsHaveSeparateBoundedStream(t *testing.T) {
	var raw, healthRaw bytes.Buffer
	start := time.Now()
	recorder, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: start, FeedbackPenalty: time.Second, BufferCapacity: 4}, &raw, nil, &healthRaw)
	if err != nil {
		t.Fatal(err)
	}
	recorder.RecordHealth(health.Transition{ID: "a", Available: false, Epoch: 1, At: start.Add(time.Second)})
	recorder.RecordHealth(health.Transition{ID: "a", Available: true, Epoch: 2, At: start.Add(3 * time.Second)})
	if err = recorder.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if raw.Len() != 0 || recorder.Recorded() != 0 || len(bytes.Split(bytes.TrimSpace(healthRaw.Bytes()), []byte{'\n'})) != 2 {
		t.Fatal("health contaminated workload counts")
	}
}
