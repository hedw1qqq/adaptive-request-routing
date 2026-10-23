package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func monoStreamFixture(t *testing.T) (string, string) {
	t.Helper()
	_, a, _ := monoFixture(t)
	raw, _ := json.Marshal(a)
	summary, _ := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "monotonic_generator_summary", "run_id": streamRun, "planned": 1, "actual": 0, "terminal": 0, "iterations": 0, "dropped_iterations": 0, "preallocated_vus": 1, "max_vus": 1, "achieved_rate_rps": 0, "clock_source": a.ClockSource, "clock_module": a.ClockModule, "go_version": a.GoVersion, "epoch_id": a.EpochID})
	envelope, _ := json.Marshal(map[string]string{"level": "info", "source": "console", "msg": "ARR_MONO_BOUND_ANCHOR " + string(raw)})
	return string(envelope) + "\n", "ARR_MONO_SUMMARY " + string(summary) + "\n"
}
func TestMonotonicProducerStream(t *testing.T) {
	anchor, summary := monoStreamFixture(t)
	input := anchor + summary
	var raw bytes.Buffer
	var kinds []string
	s := newMonotonicProducerStream(streamRun, 1<<20, &raw, func(r ProducerRecord) error {
		kinds = append(kinds, r.Kind)
		for i := range r.Payload {
			r.Payload[i] = 'x'
		}
		return nil
	}, func() {})
	for i := range input {
		if _, err := s.Write([]byte{input[i]}); err != nil {
			t.Fatal(err)
		}
	}
	if err := s.finish(); err != nil {
		t.Fatal(err)
	}
	a := <-s.monotonicAnchor
	if a.Source.Validate() != nil || !monotonic(a.Receipt) || raw.String() != input || strings.Join(kinds, ",") != "monotonic_anchor,monotonic_summary" {
		t.Fatal("source/publication corrupted", kinds)
	}
	legacy := newProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return nil }, func() {})
	if _, err := legacy.Write([]byte(input)); err == nil {
		t.Fatal("legacy reader accepted mono source")
	}
}
func TestMonotonicProducerStreamNegatives(t *testing.T) {
	a, s := monoStreamFixture(t)
	for name, input := range map[string]string{
		"legacy": streamLog(streamAnchor()), "direct": strings.Replace(a, "ARR_MONO_BOUND_ANCHOR ", "ARR_MONO_ANCHOR ", 1),
		"missing": a, "order": s + a, "duplicate": a + a + s, "mixed_summary": a + streamSummary(0) + "\n",
		"epoch": a + strings.ReplaceAll(s, monoTestEpoch, strings.Repeat("b", 32)), "count": a + strings.Replace(s, `"actual":0`, `"actual":1`, 1),
		"foreign": strings.ReplaceAll(a, streamRun, "foreign") + s, "log_source": strings.Replace(a, `"source":"console"`, `"source":"other"`, 1) + s,
		"error": a + `{"level":"error","msg":"broken"}` + "\n", "extra_summary": a + s + s,
	} {
		t.Run(name, func(t *testing.T) {
			canceled := false
			p := newMonotonicProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return nil }, func() { canceled = true })
			_, err := p.Write([]byte(input))
			if err == nil {
				err = p.finish()
			}
			if !errors.Is(err, ErrProducerOutput) || !canceled {
				t.Fatal("invalid stream accepted", err, canceled)
			}
		})
	}
	sentinel := errors.New("recorder failed")
	p := newMonotonicProducerStream(streamRun, 1<<20, io.Discard, func(ProducerRecord) error { return sentinel }, func() {})
	if _, err := p.Write([]byte(a)); !errors.Is(err, sentinel) {
		t.Fatal("recorder failure lost", err)
	}
	select {
	case <-p.monotonicAnchor:
		t.Fatal("source published before persistence")
	default:
	}
}
func TestMonotonicProducerPhase(t *testing.T) {
	for _, fail := range []bool{false, true} {
		t.Run(map[bool]string{false: "dispatch", true: "recorder_failure"}[fail], func(t *testing.T) {
			clock, source, launch := monoFixture(t)
			var calls atomic.Int64
			persisted := false
			sentinel := errors.New("binding persistence failed")
			c := phaseController(t, ControlOptions{RecordMonotonicBinding: func(b MonotonicProducerBinding) error {
				persisted = true
				b.Producer.ClockProbes[0].SentSourceNS = 0
				b.HostProbes[0].ReceivedOffsetNS = 0
				if fail {
					return sentinel
				}
				return nil
			}}, &calls)
			cfg := controlConfig(t)
			cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "ns-event", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
			if _, err := c.Initialize(context.Background(), cfg); err != nil {
				t.Fatal(err)
			}
			c.waitUntil = func(ctx context.Context, deadline time.Time) error {
				if !persisted || deadline.Sub(launch) != 2*time.Second+4010 {
					t.Fatal("dispatch before binding/incorrect origin")
				}
				if ctx.Err() != nil {
					return ctx.Err()
				}
				c.now = func() time.Time { return deadline.Add(time.Millisecond) }
				return nil
			}
			b, rows, err := c.RunMonotonicProducerEvents(context.Background(), clock, source, launch.Add(10000), 2*time.Second)
			if b.Producer.ClockProbes[0].SentSourceNS != 1000 || b.HostProbes[0].ReceivedOffsetNS != 100 || b.H1Eligible || b.H2Eligible || len(rows) != 1 {
				t.Fatal("mutated/claimed binding", b, rows)
			}
			if fail {
				if !errors.Is(err, sentinel) || rows[0].Attempted || calls.Load() != 4 {
					t.Fatal("failed record dispatched", rows, err, calls.Load())
				}
			} else if err != nil || rows[0].Outcome != "applied" || calls.Load() != 5 {
				t.Fatal(rows, err, calls.Load())
			}
			assertTimeline(t, rows[0])
			if _, _, err := c.RunMonotonicProducerEvents(context.Background(), clock, source, time.Now(), 0); err == nil {
				t.Fatal("phase replay")
			}
		})
	}
}
