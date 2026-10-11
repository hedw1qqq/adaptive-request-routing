package replica

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"regexp"
	"sync"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

func TestIndependentBootIdentityAndConcurrentTerminals(t *testing.T) {
	var mu sync.Mutex
	var rows []Event
	p, err := New(config(), Options{OnTerminal: func(e Event) { mu.Lock(); defer mu.Unlock(); rows = append(rows, e) }})
	if err != nil {
		t.Fatal(err)
	}
	q, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close(context.Background())
	b := p.Boot()
	if b.BootID == q.Boot().BootID || !regexp.MustCompile(`^[0-9a-f]{32}$`).MatchString(b.BootID) || b.Phase != "boot" || b.OffsetNS != 0 || b.TerminalCount != 0 {
		t.Fatal("invalid fresh boot", b, q.Boot())
	}
	var wg sync.WaitGroup
	for i := 0; i < 40; i++ {
		wg.Go(func() {
			_, _ = p.Do(context.Background(), contracts.WorkRequest{SchemaVersion: 1, RunID: "r", RequestID: fmt.Sprintf("synthetic:%d", i), WorkIndex: 0, WorkClass: "short"})
		})
	}
	wg.Wait()
	if err := p.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	seen := map[uint64]bool{}
	for _, e := range rows {
		if e.BootID != b.BootID || e.TerminalSequence == 0 || seen[e.TerminalSequence] {
			t.Fatal("bad boot sequence", e)
		}
		seen[e.TerminalSequence] = true
	}
	if len(seen) != 40 {
		t.Fatal("missing terminals", len(seen))
	}
	end := p.ShutdownRecord(0, 0)
	if end.BootID != b.BootID || end.OriginUTC != b.OriginUTC || end.Phase != "shutdown" || end.TerminalCount != 40 || end.OffsetNS < 0 {
		t.Fatal("bad shutdown", end)
	}
	if p.Boot() != b {
		t.Fatal("readonly boot became dynamic")
	}
}

func TestBootEndpointReadonly(t *testing.T) {
	p, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	r := httptest.NewRequest("GET", "/admin/v1/boot", nil)
	w := httptest.NewRecorder()
	AdminHandler(p).ServeHTTP(w, r)
	var b Lifecycle
	if w.Code != 200 || w.Header().Get("Content-Type") != "application/json" || json.Unmarshal(w.Body.Bytes(), &b) != nil || b != p.Boot() {
		t.Fatal("wrong boot reply", w.Code, w.Body.String())
	}
	w = httptest.NewRecorder()
	AdminHandler(p).ServeHTTP(w, httptest.NewRequest("POST", "/admin/v1/boot", nil))
	if w.Code != 405 {
		t.Fatal("mutable boot endpoint", w.Code)
	}
}

func TestLifecycleValidationAndStrictFields(t *testing.T) {
	p, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	valid := p.Boot()
	if err := valid.Validate(); err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*Lifecycle){
		"schema":         func(e *Lifecycle) { e.SchemaVersion = 2 },
		"protocol":       func(e *Lifecycle) { e.ProtocolVersion = 1 },
		"kind":           func(e *Lifecycle) { e.Kind = "foreign" },
		"phase":          func(e *Lifecycle) { e.Phase = "ready" },
		"run":            func(e *Lifecycle) { e.RunID = " " },
		"replica":        func(e *Lifecycle) { e.ReplicaID = "" },
		"boot":           func(e *Lifecycle) { e.BootID = "ABC" },
		"offset":         func(e *Lifecycle) { e.OffsetNS = -1 },
		"wall zone":      func(e *Lifecycle) { e.OriginUTC = "2026-10-11T00:00:00+03:00" },
		"wall syntax":    func(e *Lifecycle) { e.OriginUTC = "2026-10-11" },
		"wall precision": func(e *Lifecycle) { e.OriginUTC = "2026-10-11T00:00:00.1234567890Z" },
		"boot count":     func(e *Lifecycle) { e.TerminalCount = 1 },
		"boot loss":      func(e *Lifecycle) { e.Dropped = 1 },
		"boot write":     func(e *Lifecycle) { e.WriteErrors = 1 },
	} {
		t.Run(name, func(t *testing.T) {
			bad := valid
			mutate(&bad)
			if bad.Validate() == nil {
				t.Fatal("accepted invalid lifecycle", bad)
			}
		})
	}
	encoded, err := json.Marshal(valid)
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range valid.RequiredKeys() {
		for _, absent := range []bool{true, false} {
			var fields map[string]json.RawMessage
			if err := json.Unmarshal(encoded, &fields); err != nil {
				t.Fatal(err)
			}
			if absent {
				delete(fields, key)
			} else {
				fields[key] = json.RawMessage("null")
			}
			data, err := json.Marshal(fields)
			if err != nil {
				t.Fatal(err)
			}
			var decoded Lifecycle
			if contracts.DecodeStrict(data, &decoded) == nil {
				t.Fatalf("accepted absent/null %s", key)
			}
		}
	}
	shutdown := p.ShutdownRecord(2, 3)
	if shutdown.Validate() != nil || shutdown.Phase != "shutdown" || shutdown.Dropped != 2 || shutdown.WriteErrors != 3 {
		t.Fatal("loss counters were suppressed", shutdown)
	}
}
