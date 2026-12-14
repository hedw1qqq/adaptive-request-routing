package replica

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"testing/synctest"
	"time"
)

func control(p *Pool, action string, seq int) ServiceCommand {
	return ServiceCommand{Version: 1, RunID: "r", ReplicaID: "replica-a", BootID: p.bootID, EventID: action, Sequence: seq, Action: action}
}

func TestServicePauseRemainingDemand(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		events := make(chan Event, 4)
		p, err := New(config(), Options{ResearchPause: true, OnTerminal: func(e Event) { events <- e }})
		if err != nil {
			t.Fatal(err)
		}
		defer p.Close(context.Background())
		go p.Do(context.Background(), request(0))
		synctest.Wait()
		time.Sleep(4 * time.Millisecond)
		pause, status := p.applyService(control(p, "pause", 1))
		if status != 200 {
			t.Fatal(status)
		}
		go p.Do(context.Background(), request(1))
		synctest.Wait()
		go p.Do(context.Background(), request(2))
		synctest.Wait()
		if _, err := p.Do(context.Background(), request(3)); err != ErrQueueFull {
			t.Fatal(err)
		}
		if e := <-events; e.Outcome != "queue_full" {
			t.Fatal(e)
		}
		time.Sleep(1250 * time.Millisecond)
		synctest.Wait()
		if s := p.Snapshot(); s.Executing != 1 || s.Queued != 2 || !s.Ready || len(events) != 0 {
			t.Fatal(s)
		}
		resume, status := p.applyService(control(p, "resume", 2))
		if status != 200 || resume.Applied-pause.Applied != 1250000000 {
			t.Fatal(resume)
		}
		time.Sleep(5 * time.Millisecond)
		synctest.Wait()
		if len(events) != 0 {
			t.Fatal("early completion")
		}
		for i := range 3 {
			e := <-events
			if e.RequestID != request(uint64(i)).RequestID || e.Outcome != "success" {
				t.Fatal(e)
			}
			if i == 0 && *e.ServiceDurationNS != 1260000000 {
				t.Fatal(*e.ServiceDurationNS)
			}
		}
	})
}

func TestServicePauseCancellationAndClose(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		events := make(chan Event, 4)
		p, err := New(config(), Options{ResearchPause: true, OnTerminal: func(e Event) { events <- e }})
		if err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithCancel(context.Background())
		go p.Do(ctx, request(0))
		synctest.Wait()
		p.applyService(control(p, "pause", 1))
		go p.Do(ctx, request(1))
		synctest.Wait()
		cancel()
		synctest.Wait()
		if s := p.Snapshot(); s.Assigned != 0 || s.Queued != 0 || len(events) != 2 {
			t.Fatal(s)
		}
		for range 2 {
			if e := <-events; e.Outcome != "client_cancel" {
				t.Fatal(e)
			}
		}
		go p.Do(context.Background(), request(2))
		synctest.Wait()
		if err := p.Close(context.Background()); err != nil {
			t.Fatal(err)
		}
		if len(events) != 1 || (<-events).Outcome != "unavailable" {
			t.Fatal("shutdown terminal")
		}
	})
}

func TestResearchPauseHTTP(t *testing.T) {
	p, err := New(config(), Options{ResearchPause: true})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	admin := httptest.NewServer(AdminHandler(p))
	defer admin.Close()
	client := &http.Client{Timeout: time.Second}
	send := func(c ServiceCommand, want int) ServiceAck {
		t.Helper()
		body, _ := json.Marshal(c)
		req, _ := http.NewRequest("PUT", admin.URL+"/admin/research/v1/service", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		resp, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		if resp.StatusCode != want {
			t.Fatalf("status %d want %d", resp.StatusCode, want)
		}
		var ack ServiceAck
		if want == 200 {
			if err := json.NewDecoder(resp.Body).Decode(&ack); err != nil || ack.Command != c || ack.Lower > ack.Applied || ack.Applied > ack.Upper {
				t.Fatal(ack, err)
			}
		}
		return ack
	}
	pause := control(p, "pause", 1)
	stale := pause
	stale.BootID = "old"
	send(stale, 400)
	send(control(p, "resume", 1), 409)
	ack := send(pause, 200)
	for _, path := range []string{"/readyz", "/healthz"} {
		resp, err := client.Get(admin.URL + path)
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		if resp.StatusCode != 200 {
			t.Fatal(path)
		}
	}
	send(control(p, "resume", 3), 409)
	send(control(p, "resume", 2), 200)
	if send(pause, 200) != ack {
		t.Fatal("changed replay")
	}
	if _, err := p.Do(context.Background(), request(0)); err != nil {
		t.Fatal(err)
	}
}

func TestPauseOptIn(t *testing.T) {
	c := config()
	p, err := New(c, Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	for _, h := range []http.Handler{AdminHandler(p), DataHandler(p)} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("PUT", "/admin/research/v1/service", nil))
		if w.Code != 404 {
			t.Fatal(w.Code)
		}
	}
	c.Workload.Profile = "cpu"
	c.Workload.CPUIterations = 10
	if _, err := New(c, Options{ResearchPause: true}); err == nil {
		t.Fatal("CPU pause accepted")
	}
}

func TestPausedRunningDeadlineAndShutdown(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		events := make(chan Event, 3)
		c := config()
		c.Workers = 2
		p, err := New(c, Options{ResearchPause: true, OnTerminal: func(e Event) { events <- e }})
		if err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
		defer cancel()
		go p.Do(ctx, request(0))
		go p.Do(context.Background(), request(1))
		synctest.Wait()
		if s := p.Snapshot(); s.Executing != 2 {
			t.Fatal(s)
		}
		if _, status := p.applyService(control(p, "pause", 1)); status != 200 {
			t.Fatal(status)
		}
		go p.Do(context.Background(), request(2))
		synctest.Wait()
		time.Sleep(21 * time.Millisecond)
		synctest.Wait()
		if len(events) != 1 || (<-events).Outcome != "client_cancel" {
			t.Fatal("deadline lost")
		}
		if s := p.Snapshot(); s.Executing != 1 || s.Queued != 1 {
			t.Fatal(s)
		}
		if err := p.Close(context.Background()); err != nil {
			t.Fatal(err)
		}
		if len(events) != 2 {
			t.Fatal("missing terminal")
		}
		for range 2 {
			if e := <-events; e.Outcome != "unavailable" {
				t.Fatal(e)
			}
		}
	})
}
