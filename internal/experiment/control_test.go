package experiment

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
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

func controlConfig(t *testing.T) Config {
	t.Helper()
	c, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	c.Events = []ConfigEvent{}
	return c
}

func echoAdmin(w http.ResponseWriter, r *http.Request) {
	var s contracts.AdminState
	if r.Method != http.MethodPut || r.URL.Path != "/admin/v1/state" {
		http.Error(w, "bad command", 400)
		return
	}
	if err := json.NewDecoder(r.Body).Decode(&s); err != nil {
		http.Error(w, "bad body", 400)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(contracts.AdminResponse{EventID: s.EventID, State: s, AppliedAtUTC: time.Now().UTC().Format(time.RFC3339Nano), ReplicaOffsetNS: 1})
}

func controlTargets(t *testing.T, handler http.HandlerFunc) []AdminTarget {
	t.Helper()
	targets := make([]AdminTarget, 4)
	for i := range targets {
		s := httptest.NewServer(handler)
		t.Cleanup(s.Close)
		targets[i] = AdminTarget{ID: fmt.Sprintf("replica-%d", i+1), Origin: s.URL}
	}
	return targets
}

func controller(t *testing.T, targets []AdminTarget, opts ControlOptions) *Controller {
	t.Helper()
	if opts.Timeout == 0 {
		opts.Timeout = time.Second
	}
	c, err := NewController("test-control", targets, opts)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(c.Close)
	return c
}

func assertTimeline(t *testing.T, e TimelineEvent) {
	t.Helper()
	b, err := json.Marshal(e)
	if err != nil {
		t.Fatal(err)
	}
	v, err := strictJSON(b)
	if err != nil {
		t.Fatal(err)
	}
	if err := schemas.Validate("timeline", v); err != nil {
		t.Fatal(string(b), err)
	}
	if err := e.Validate(); err != nil {
		t.Fatal(e, err)
	}
}

// Optional cross-language export consists solely of synthetic control fixtures.
func exportControlFixture(t *testing.T, name string, rows []TimelineEvent) {
	t.Helper()
	dir := os.Getenv("ARR_CONTROL_FIXTURE_DIR")
	if dir == "" {
		return
	}
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	f, err := os.Create(filepath.Join(dir, name+".jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	encoder := json.NewEncoder(f)
	for _, row := range rows {
		if err := encoder.Encode(row); err != nil {
			_ = f.Close()
			t.Fatal(err)
		}
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
}

func TestControllerRealReplicaInitializationAndEvents(t *testing.T) {
	cfg := controlConfig(t)
	cfg.InitialStates[3].State.ServiceMultiplier = 5
	cfg.Events = []ConfigEvent{
		{OffsetS: 0, EventID: "degrade", Type: "state", ReplicaIDs: []string{"replica-1", "replica-2"}, State: &FaultState{ServiceMultiplier: 3, Available: true}},
		{OffsetS: .001, EventID: "recover", Type: "state", ReplicaIDs: []string{"replica-1", "replica-2"}, State: &FaultState{ServiceMultiplier: 1, Available: true}},
	}
	targets := make([]AdminTarget, 4)
	pools := make([]*replica.Pool, 4)
	for i := range targets {
		id := fmt.Sprintf("replica-%d", i+1)
		p, err := replica.New(replica.Config{ID: id, RunID: "test-control", Workers: 1, QueueCapacity: 1, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: time.Millisecond, Short: time.Millisecond, Long: time.Millisecond, ResponseBytes: 1}}, replica.Options{})
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = p.Close(context.Background()) })
		server := httptest.NewServer(replica.AdminHandler(p))
		t.Cleanup(server.Close)
		targets[i], pools[i] = AdminTarget{ID: id, Origin: server.URL}, p
	}
	var recorded []TimelineEvent
	c := controller(t, targets, ControlOptions{Record: func(e TimelineEvent) error {
		recorded = append(recorded, e)
		if e.State != nil {
			e.State.ServiceMultiplier = 999
		}
		return nil
	}})
	init, err := c.Initialize(context.Background(), cfg)
	if err != nil || len(init) != 4 {
		t.Fatal(init, err)
	}
	if pools[3].Snapshot().State.ServiceMultiplier != 5 {
		t.Fatal("initial heterogeneity lost")
	}
	for _, e := range init {
		assertTimeline(t, e)
		if e.Phase != "initialization" || e.Outcome != "applied" || e.AnchorUncertaintyNS != nil || e.State.ServiceMultiplier == 999 {
			t.Fatal(e)
		}
	}
	u := time.Millisecond
	anchor := TimeAnchor{Origin: time.Now(), Uncertainty: &u}
	events, err := c.RunEvents(context.Background(), anchor)
	if err != nil || len(events) != 4 {
		t.Fatal(events, err)
	}
	for i, e := range events {
		assertTimeline(t, e)
		if e.Phase != "measurement" || e.Outcome != "applied" || e.ReportedAppliedUTC == nil || *e.AnchorUncertaintyNS != int64(u) || e.State.ServiceMultiplier == 999 {
			t.Fatal(e)
		}
		if i < 2 && e.EventID != "degrade" || i >= 2 && e.EventID != "recover" {
			t.Fatal("unstable event order")
		}
	}
	if pools[0].Snapshot().State.ServiceMultiplier != 1 || len(recorded) != 8 {
		t.Fatal("missing completion")
	}
	exportControlFixture(t, "real-replica", append(init, events...))
	if _, err := c.RunEvents(context.Background(), anchor); err == nil {
		t.Fatal("replayed batch")
	}
	if _, err := c.Initialize(context.Background(), cfg); err == nil {
		t.Fatal("reinitialized controller")
	}
}

func TestControllerInvalidAckNeverClaimsApplication(t *testing.T) {
	for _, variant := range []string{"status", "missing", "duplicate", "echo", "run", "event", "state-event", "multiplier", "probability", "timestamp", "negative", "mime", "oversized", "trailing", "null", "case"} {
		t.Run(variant, func(t *testing.T) {
			var count atomic.Int32
			targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) {
				count.Add(1)
				var s contracts.AdminState
				_ = json.NewDecoder(r.Body).Decode(&s)
				body, _ := json.Marshal(contracts.AdminResponse{EventID: s.EventID, State: s, AppliedAtUTC: "2026-10-10T12:00:00Z", ReplicaOffsetNS: 0})
				text := string(body)
				w.Header().Set("Content-Type", "application/json")
				switch variant {
				case "status":
					w.WriteHeader(503)
				case "missing":
					text = strings.Replace(text, `,"replica_offset_ns":0`, "", 1)
				case "duplicate":
					text = strings.Replace(text, `"replica_offset_ns":0`, `"replica_offset_ns":0,"replica_offset_ns":0`, 1)
				case "echo":
					text = strings.ReplaceAll(text, `"available":true`, `"available":false`)
				case "run":
					text = strings.Replace(text, `"run_id":"test-control"`, `"run_id":"foreign"`, 1)
				case "event":
					text = strings.Replace(text, `"event_id":"`+s.EventID+`"`, `"event_id":"foreign"`, 1)
				case "state-event":
					old := `"event_id":"` + s.EventID + `"`
					at := strings.LastIndex(text, old)
					text = text[:at] + `"event_id":"foreign"` + text[at+len(old):]
				case "multiplier":
					text = strings.Replace(text, `"service_multiplier":1`, `"service_multiplier":2`, 1)
				case "probability":
					text = strings.Replace(text, `"fail_probability":0`, `"fail_probability":0.5`, 1)
				case "timestamp":
					text = strings.Replace(text, "2026-10-10T12:00:00Z", "untrusted", 1)
				case "negative":
					text = strings.Replace(text, `"replica_offset_ns":0`, `"replica_offset_ns":-1`, 1)
				case "mime":
					w.Header().Set("Content-Type", "text/plain")
				case "oversized":
					text += strings.Repeat(" ", 8193)
				case "trailing":
					text += "{}"
				case "null":
					text = strings.Replace(text, `"available":true`, `"available":null`, 1)
				case "case":
					text = strings.Replace(text, `"event_id"`, `"Event_ID"`, 1)
				}
				_, _ = w.Write([]byte(text))
			})
			c := controller(t, targets, ControlOptions{})
			records, err := c.Initialize(context.Background(), controlConfig(t))
			if err == nil || len(records) != 4 || count.Load() != 4 {
				t.Fatal("missing failure/no retry guarantee", err, count.Load())
			}
			for _, e := range records {
				assertTimeline(t, e)
				if !e.Attempted || e.Outcome != "failed" || e.SentUTC == nil || e.ActualLowerOffsetNS != nil || e.ActualUpperOffsetNS != nil || e.FailureReason == nil {
					t.Fatal(e)
				}
			}
			exportControlFixture(t, "invalid-"+variant, records)
			if _, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()}); err == nil {
				t.Fatal("failed initialization opened measurement")
			}
		})
	}
}

func TestControllerNoRedirectAndTimeout(t *testing.T) {
	var redirected atomic.Int32
	sink := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { redirected.Add(1); echoAdmin(w, r) }))
	defer sink.Close()
	for _, mode := range []string{"redirect", "timeout"} {
		t.Run(mode, func(t *testing.T) {
			release := make(chan struct{})
			targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) {
				if mode == "redirect" {
					http.Redirect(w, r, sink.URL+"/admin/v1/state", 307)
					return
				}
				<-release
				echoAdmin(w, r)
			})
			c := controller(t, targets, ControlOptions{Timeout: 20 * time.Millisecond})
			records, err := c.Initialize(context.Background(), controlConfig(t))
			close(release)
			if err == nil || len(records) != 4 || redirected.Load() != 0 {
				t.Fatal(err, records)
			}
			for _, e := range records {
				assertTimeline(t, e)
				if e.ActualLowerOffsetNS != nil {
					t.Fatal("timeout/redirect invented application")
				}
			}
		})
	}
}

func TestControllerParallelTargetsAndCanceledFutureEvents(t *testing.T) {
	entered := make(chan struct{}, 4)
	release := make(chan struct{})
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) { entered <- struct{}{}; <-release; echoAdmin(w, r) })
	c := controller(t, targets, ControlOptions{})
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 60, EventID: "future", Type: "state", ReplicaIDs: []string{"replica-1", "replica-2"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
	done := make(chan error, 1)
	go func() { _, err := c.Initialize(context.Background(), cfg); done <- err }()
	for range 4 {
		select {
		case <-entered:
		case <-time.After(time.Second):
			close(release)
			t.Fatal("targets serialized")
		}
	}
	close(release)
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	// Caller mutation must not rewrite the registered command snapshot.
	cfg.Events[0].State.ServiceMultiplier = 9
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	records, err := c.RunEvents(ctx, TimeAnchor{Origin: time.Now()})
	if !errors.Is(err, context.Canceled) || len(records) != 2 {
		t.Fatal(err, records)
	}
	for _, e := range records {
		assertTimeline(t, e)
		if e.Attempted || e.SentUTC != nil || e.AckUTC != nil || e.ActualLowerOffsetNS != nil || e.State.ServiceMultiplier != 5 {
			t.Fatal(e)
		}
	}
	exportControlFixture(t, "canceled-events", records)
}

type fakeProcesses struct {
	stopped, started atomic.Int32
	fail             bool
}

func (p *fakeProcesses) Stop(context.Context, string) error {
	p.stopped.Add(1)
	if p.fail {
		return errors.New("stop failed")
	}
	return nil
}
func (p *fakeProcesses) Start(context.Context, string) error { p.started.Add(1); return nil }

func TestControllerProcessAndRecorderFailures(t *testing.T) {
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "stop", Type: "stop", ReplicaIDs: []string{"replica-4"}}, {OffsetS: .001, EventID: "start", Type: "start", ReplicaIDs: []string{"replica-4"}}}
	targets := controlTargets(t, echoAdmin)
	missing := controller(t, targets, ControlOptions{})
	if _, err := missing.Initialize(context.Background(), cfg); err == nil {
		t.Fatal("unimplemented process commands accepted")
	}
	p := &fakeProcesses{fail: true}
	c := controller(t, targets, ControlOptions{Processes: p})
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	records, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()})
	if err == nil || len(records) != 2 || p.stopped.Load() != 1 || p.started.Load() != 1 || records[0].ActualLowerOffsetNS != nil || records[1].Outcome != "applied" {
		t.Fatal(err, records)
	}
	for _, e := range records {
		assertTimeline(t, e)
		if e.State != nil || e.ReportedAppliedUTC != nil {
			t.Fatal(e)
		}
	}
	exportControlFixture(t, "process-fake", records)
	sinkErr := errors.New("disk failed")
	c = controller(t, targets, ControlOptions{Record: func(TimelineEvent) error { return sinkErr }})
	records, err = c.Initialize(context.Background(), controlConfig(t))
	if !errors.Is(err, sinkErr) || len(records) != 4 {
		t.Fatal("sink failure lost records", err)
	}
	for _, e := range records {
		if e.Outcome != "applied" {
			t.Fatal("sink failure rewrote real application")
		}
	}
	if _, err = c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()}); err == nil {
		t.Fatal("sink failure did not invalidate initialization")
	}
}

func TestControllerPreflightAndAnchorValidation(t *testing.T) {
	targets := controlTargets(t, echoAdmin)
	for _, mutate := range []func([]AdminTarget){func(a []AdminTarget) { a[1].Origin = a[0].Origin + "/" }, func(a []AdminTarget) { a[1].ID = a[0].ID }, func(a []AdminTarget) { a[0].Origin += "/path" }, func(a []AdminTarget) { a[0].ID = " " }} {
		x := append([]AdminTarget(nil), targets...)
		mutate(x)
		if c, err := NewController("test-control", x, ControlOptions{Timeout: time.Second}); err == nil {
			c.Close()
			t.Fatal("invalid target accepted")
		}
	}
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "init-state-0", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 1, Available: true}}}
	c := controller(t, targets, ControlOptions{})
	if _, err := c.Initialize(context.Background(), cfg); err == nil {
		t.Fatal("initialization/measurement ID collision")
	}
	c = controller(t, targets, ControlOptions{})
	if _, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()}); err == nil {
		t.Fatal("measurement before initialization")
	}
	if _, err := c.Initialize(context.Background(), controlConfig(t)); err != nil {
		t.Fatal(err)
	}
	negative := -time.Nanosecond
	for _, a := range []TimeAnchor{{}, {Origin: time.Now(), Uncertainty: &negative}, {Origin: time.Now().Add(time.Hour)}} {
		if _, err := c.RunEvents(context.Background(), a); err == nil {
			t.Fatal("invalid anchor accepted")
		}
	}
	if _, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now().Round(0)}); err == nil {
		t.Fatal("wall-only origin cannot establish host elapsed time")
	}
	if _, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()}); err != nil {
		t.Fatal("preflight consumed ledger", err)
	}
}

func TestControllerCanceledInitializeAndClose(t *testing.T) {
	var count atomic.Int32
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) { count.Add(1); echoAdmin(w, r) })
	c := controller(t, targets, ControlOptions{})
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	rows, err := c.Initialize(ctx, controlConfig(t))
	if !errors.Is(err, context.Canceled) || count.Load() != 0 || len(rows) != 4 {
		t.Fatal("canceled initialization dispatched or lost cause", err, count.Load())
	}
	for _, e := range rows {
		assertTimeline(t, e)
		if e.Attempted {
			t.Fatal(e)
		}
	}
	c = controller(t, targets, ControlOptions{})
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 60, EventID: "future", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	waiting := make(chan struct{})
	c.waitUntil = func(ctx context.Context, _ time.Time) error { close(waiting); <-ctx.Done(); return ctx.Err() }
	done := make(chan error, 1)
	go func() { _, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()}); done <- err }()
	<-waiting
	c.Close()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("Close leaked pending scheduler")
	}
	if count.Load() != 4 {
		t.Fatal("Close dispatched future command")
	}
}

func TestControllerMeasuredOffsetsUseHostClock(t *testing.T) {
	targets := controlTargets(t, echoAdmin)
	c := controller(t, targets, ControlOptions{})
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 1, EventID: "degrade", Type: "state", ReplicaIDs: []string{"replica-1"}, State: &FaultState{ServiceMultiplier: 5, Available: true}}}
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	base := time.Now()
	calls := 0
	c.now = func() time.Time {
		calls++
		switch calls {
		case 1:
			return base
		case 2:
			return base.Add(1002 * time.Millisecond)
		default:
			return base.Add(1005 * time.Millisecond)
		}
	}
	c.waitUntil = func(_ context.Context, deadline time.Time) error {
		if deadline.Sub(base) != time.Second {
			t.Error("wrong event deadline", deadline.Sub(base))
		}
		return nil
	}
	u := 2 * time.Millisecond
	rows, err := c.RunEvents(context.Background(), TimeAnchor{Origin: base, Uncertainty: &u})
	if err != nil || len(rows) != 1 {
		t.Fatal(err, rows)
	}
	e := rows[0]
	if e.PlannedOffsetNS != int64(time.Second) || *e.ActualLowerOffsetNS != int64(1002*time.Millisecond) || *e.ActualUpperOffsetNS != int64(1005*time.Millisecond) || *e.AnchorUncertaintyNS != int64(u) {
		t.Fatal("planned, host and anchor intervals conflated", e)
	}
	assertTimeline(t, e)
}

func TestControllerBoundsLedgerBeforeSending(t *testing.T) {
	var calls atomic.Int32
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) { calls.Add(1); echoAdmin(w, r) })
	c := controller(t, targets, ControlOptions{})
	cfg := controlConfig(t)
	for i := range 1024 {
		cfg.Events = append(cfg.Events, ConfigEvent{OffsetS: float64(i), EventID: fmt.Sprintf("event-%d", i), Type: "state", ReplicaIDs: []string{"replica-1", "replica-2", "replica-3", "replica-4"}, State: &FaultState{ServiceMultiplier: 1, Available: true}})
	}
	// Keep offsets within a valid measurement interval; failure must be capacity.
	cfg.Arrivals.Stages[0].DurationS = 2000
	if _, err := c.Initialize(context.Background(), cfg); err == nil || !strings.Contains(err.Error(), "4096") {
		t.Fatal("ledger bound not checked", err)
	}
	if calls.Load() != 0 {
		t.Fatal("preflight dispatched commands")
	}
}

func TestControllerDoesNotReplayConnectionFailure(t *testing.T) {
	var calls atomic.Int32
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		conn, _, err := w.(http.Hijacker).Hijack()
		if err != nil {
			t.Error(err)
			return
		}
		_ = conn.Close()
	})
	c := controller(t, targets, ControlOptions{})
	rows, err := c.Initialize(context.Background(), controlConfig(t))
	if err == nil || len(rows) != 4 || calls.Load() != 4 {
		t.Fatal("connection failure replayed", err, calls.Load())
	}
	for _, e := range rows {
		assertTimeline(t, e)
		if e.AckUTC != nil || e.ActualUpperOffsetNS != nil {
			t.Fatal("invented network ACK")
		}
	}
}

type lateProcess struct{}

func (lateProcess) Stop(ctx context.Context, _ string) error   { <-ctx.Done(); return nil }
func (lateProcess) Start(ctx context.Context, id string) error { return lateProcess{}.Stop(ctx, id) }

func TestControllerProcessCannotClaimAckAfterDeadline(t *testing.T) {
	c := controller(t, controlTargets(t, echoAdmin), ControlOptions{Timeout: 20 * time.Millisecond, Processes: lateProcess{}})
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "stop", Type: "stop", ReplicaIDs: []string{"replica-4"}}}
	if _, err := c.Initialize(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	rows, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()})
	if !errors.Is(err, context.DeadlineExceeded) || len(rows) != 1 || rows[0].Outcome != "failed" || rows[0].ActualLowerOffsetNS != nil {
		t.Fatal("late adapter result claimed bounded success", err, rows)
	}
}

func TestTimelineTimestampContractMatchesPython(t *testing.T) {
	for _, value := range []string{"2026-10-10T12:00:00.1234567890Z", "0000-01-01T00:00:00Z", "2026-10-10T12:00:00+03:00", "2026-02-30T12:00:00Z"} {
		if validUTC(value) {
			t.Fatal("noncontract timestamp accepted", value)
		}
	}
	if !validUTC("2026-10-10T12:00:00.123456789Z") || !validUTC("2026-10-10T12:00:00+00:00") {
		t.Fatal("valid UTC rejected")
	}
}

func TestControllerRejectsInvalidUTF8Ack(t *testing.T) {
	targets := controlTargets(t, func(w http.ResponseWriter, r *http.Request) {
		var s contracts.AdminState
		_ = json.NewDecoder(r.Body).Decode(&s)
		body, _ := json.Marshal(contracts.AdminResponse{EventID: s.EventID, State: s, AppliedAtUTC: time.Now().UTC().Format(time.RFC3339Nano), ReplicaOffsetNS: 0})
		// encoding/json would silently replace this invalid byte with U+FFFD,
		// making the foreign wire value appear to match the legitimate run ID.
		body = bytes.ReplaceAll(body, []byte("\uFFFD"), []byte{0xff})
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(body)
	})
	c, err := NewController("test-\uFFFD", targets, ControlOptions{Timeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(c.Close)
	rows, err := c.Initialize(context.Background(), controlConfig(t))
	if err == nil || len(rows) != 4 {
		t.Fatal("malformed UTF8 matched after silent replacement", err, rows)
	}
	for _, e := range rows {
		assertTimeline(t, e)
		if e.Outcome != "failed" || e.ActualLowerOffsetNS != nil {
			t.Fatal(e)
		}
	}
}
