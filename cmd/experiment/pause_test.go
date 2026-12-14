package main

import (
	"context"
	"encoding/json"

	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

func TestPauseCheck(t *testing.T) {
	for _, mode := range []string{"normal", "lost", "cancel", "foreign", "conflict"} {
		t.Run(mode, func(t *testing.T) {
			p, err := replica.New(replica.Config{ID: "replica-a", RunID: "r", Workers: 1, QueueCapacity: 2, FaultSeed: 7, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: 10 * time.Millisecond, Short: 10 * time.Millisecond, Long: 10 * time.Millisecond, ResponseBytes: 256}}, replica.Options{ResearchPause: true})
			if err != nil {
				t.Fatal(err)
			}
			defer p.Close(context.Background())
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			admin := replica.AdminHandler(p)
			calls := make(chan string, 10)
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method == "PUT" {
					rec := httptest.NewRecorder()
					if mode == "conflict" {
						calls <- "conflict"
						w.WriteHeader(409)
						return
					}
					admin.ServeHTTP(rec, r)
					var ack replica.ServiceAck
					if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &ack) != nil {
						t.Errorf("status %d", rec.Code)
						w.WriteHeader(500)
						return
					}
					calls <- ack.Command.Action
					if ack.Command.Action == "pause" {
						if mode == "lost" {
							return
						}
						if mode == "cancel" {
							cancel()
						}
					}
					w.Header().Set("Content-Type", "application/json")
					w.Write(rec.Body.Bytes())
					return
				}
				admin.ServeHTTP(w, r)
			}))
			defer server.Close()
			path := filepath.Join(t.TempDir(), "control.jsonl")
			id := "r"
			if mode == "foreign" {
				id = "other"
			}
			args := []string{"pause-check", "--admin", server.URL, "--run-id", id, "--replica-id", "replica-a", "--out", path}
			err = runContext(ctx, args, io.Discard)
			if (err == nil) != (mode == "normal") {
				t.Fatalf("unexpected result %v", err)
			}
			if run(args, io.Discard) == nil {
				t.Fatal("overwrote journal")
			}
			server.Close()
			if mode == "foreign" {
				if len(calls) != 0 {
					t.Fatal("changed foreign replica")
				}
				return
			}
			if mode == "conflict" {
				if len(calls) != 1 {
					t.Fatal("resumed another pause")
				}
				return
			}
			if len(calls) != 2 || <-calls != "pause" || <-calls != "resume" {
				t.Fatal("missing recovery")
			}
			if mode == "normal" {
				f, e := os.Open(path)
				if e != nil {
					t.Fatal(e)
				}
				defer f.Close()
				d := json.NewDecoder(f)
				for i := 0; i < 2; i++ {
					var row struct {
						Ack     replica.ServiceAck
						Planned int64 `json:"planned_ns"`
					}
					if d.Decode(&row) != nil || row.Ack.Command.Sequence != i+1 || row.Planned != int64(i)*1250000000 {
						t.Fatal(row)
					}
				}
				if d.Decode(new(any)) != io.EOF {
					t.Fatal("extra records")
				}
			}
		})
	}
}

func TestPauseReplayFixture(t *testing.T) {
	dir := os.Getenv("ARR_PAUSE_FIXTURE_DIR")
	if dir == "" {
		t.Skip("set ARR_PAUSE_FIXTURE_DIR to a fresh directory")
	}
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	events := make(chan replica.Event, 1)
	delay := 300 * time.Millisecond
	work := replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: delay, Short: delay, Long: delay, ResponseBytes: 256}
	p, err := replica.New(replica.Config{ID: "replica-a", RunID: "w2-functional", Workers: 1, QueueCapacity: 2, FaultSeed: 7, Workload: work}, replica.Options{ResearchPause: true, OnTerminal: func(e replica.Event) { events <- e }})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close(context.Background())
	srv := httptest.NewServer(replica.AdminHandler(p))
	defer srv.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	done := make(chan error, 1)
	go func() {
		_, err := p.Do(ctx, contracts.WorkRequest{SchemaVersion: 1, RunID: "w2-functional", RequestID: "w2:0", WorkClass: work.Class(0)})
		done <- err
	}()
	for p.Snapshot().Executing == 0 {
		select {
		case err := <-done:
			t.Fatalf("ended before pause: %v", err)
		case <-ctx.Done():
			t.Fatal(ctx.Err())
		case <-time.After(time.Millisecond):
		}
	}
	if err := runContext(ctx, []string{"pause-check", "--run-id", "w2-functional", "--replica-id", "replica-a", "--admin", srv.URL, "--out", filepath.Join(dir, "service.jsonl")}, io.Discard); err != nil {
		t.Fatal(err)
	}
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if err := p.Close(ctx); err != nil {
		t.Fatal(err)
	}
	f, err := os.OpenFile(filepath.Join(dir, "physical.jsonl"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	enc := json.NewEncoder(f)
	for _, row := range []any{p.Boot(), <-events, p.ShutdownRecord(0, 0)} {
		if err := enc.Encode(row); err != nil {
			t.Fatal(err)
		}
	}
}
