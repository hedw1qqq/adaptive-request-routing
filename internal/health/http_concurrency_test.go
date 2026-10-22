package health

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

// Exercise the public balancer, common health, HTTP transports and real bounded
// pools together. The execution gate proves overlap without timed sleeps. These
// are functional checks, not measurements of policy performance.
func TestAllProfilesConcurrentHTTPCancellationAndDrain(t *testing.T) {
	for _, profile := range httpPolicyProfiles() {
		t.Run(string(profile.policy)+"/"+string(profile.variant), func(t *testing.T) {
			const count = 32
			ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
			defer cancel()
			gate := make(chan struct{})
			var release sync.Once
			defer release.Do(func() { close(gate) })
			entered, cancelStarted := make(chan struct{}, count), make(chan struct{}, 1)
			physical := make(chan replica.Event, count+1)
			var pools []*replica.Pool
			var members []routing.Replica
			var endpoints []router.Endpoint
			for _, id := range []string{"a", "b"} {
				p, err := replica.New(replica.Config{ID: id, RunID: "r", Workers: 2, QueueCapacity: count,
					Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: time.Millisecond,
						Short: time.Millisecond, Long: time.Millisecond, ResponseBytes: 256}}, replica.Options{
					Execute: func(c context.Context, r contracts.WorkRequest, _ float64) (string, error) {
						if r.WorkIndex == 1000 {
							cancelStarted <- struct{}{}
							<-c.Done()
							return "", c.Err()
						}
						entered <- struct{}{}
						select {
						case <-gate:
							return strings.Repeat("x", 256), nil
						case <-c.Done():
							return "", c.Err()
						}
					}, OnTerminal: func(e replica.Event) { physical <- e },
				})
				if err != nil {
					t.Fatal(err)
				}
				pools = append(pools, p)
				s := httptest.NewServer(replica.DataHandler(p))
				t.Cleanup(s.Close)
				t.Cleanup(func() {
					cleanup, stop := context.WithTimeout(context.Background(), time.Second)
					defer stop()
					if err := p.Close(cleanup); err != nil {
						t.Error(err)
					}
				})
				members = append(members, routing.Replica{ID: routing.ReplicaID(id), InitiallyAvailable: true})
				endpoints = append(endpoints, router.Endpoint{ID: routing.ReplicaID(id), URL: s.URL})
			}
			config, err := routing.ConfigFor(profile.policy, profile.variant)
			if err != nil {
				t.Fatal(err)
			}
			b, err := routing.New(config, members, routing.Options{RoutingSeed: 42})
			if err != nil {
				t.Fatal(err)
			}
			m, err := New(DefaultConfig(), b, Options{})
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() {
				cleanup, stop := context.WithTimeout(context.Background(), time.Second)
				defer stop()
				if err := m.Close(cleanup); err != nil {
					t.Error(err)
				}
			})
			events := make(chan router.Terminal, count+1)
			h, err := router.New(router.Config{RunID: "r", Endpoints: endpoints, Deadline: 5 * time.Second,
				DialTimeout: time.Second, MaxInflight: 64, RequestLimit: 4096, WorkloadProfile: "delay", ResponseBytes: 256},
				m, router.Options{OnTerminal: func(e router.Terminal) { events <- e }})
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(h.CloseIdleConnections)
			front := httptest.NewServer(h)
			t.Cleanup(front.Close)
			client := front.Client()
			post := func(c context.Context, index uint64) error {
				work := contracts.WorkRequest{SchemaVersion: 1, RunID: "r", RequestID: fmt.Sprintf("r:%d", index), WorkIndex: index, WorkClass: "short"}
				body, err := json.Marshal(work)
				if err != nil {
					return err
				}
				req, err := http.NewRequestWithContext(c, "POST", front.URL+"/v1/work", bytes.NewReader(body))
				if err != nil {
					return err
				}
				req.Header.Set("Content-Type", "application/json")
				resp, err := client.Do(req)
				if err != nil {
					return err
				}
				defer resp.Body.Close()
				body, err = io.ReadAll(io.LimitReader(resp.Body, 4097))
				if err != nil {
					return err
				}
				var result contracts.WorkResponse
				if resp.StatusCode != 200 {
					return fmt.Errorf("HTTP %d: %s", resp.StatusCode, body)
				}
				if err := contracts.DecodeStrict(body, &result); err != nil {
					return err
				}
				if result.RequestID != work.RequestID || result.RunID != "r" || result.Result != strings.Repeat("x", 256) || (result.ReplicaID != "a" && result.ReplicaID != "b") {
					return fmt.Errorf("mismatched response: %+v", result)
				}
				return nil
			}
			done := make(chan error, count)
			for i := range count {
				go func() { done <- post(ctx, uint64(i)) }()
			}
			for range 2 {
				select {
				case <-entered:
				case <-ctx.Done():
					t.Fatal("no concurrent worker overlap", ctx.Err())
				}
			}
			if b.Snapshot().Inflight < 2 {
				t.Fatal("overlap did not hold reservations")
			}
			release.Do(func() { close(gate) })
			for range count {
				select {
				case err := <-done:
					if err != nil {
						t.Fatal(err)
					}
				case <-ctx.Done():
					t.Fatal(ctx.Err())
				}
			}
			cancelCtx, stop := context.WithCancel(ctx)
			defer stop()
			go func() { done <- post(cancelCtx, 1000) }()
			select {
			case <-cancelStarted:
			case <-ctx.Done():
				t.Fatal("cancel request never reached worker")
			}
			stop()
			select {
			case err := <-done:
				if !errors.Is(err, context.Canceled) {
					t.Fatal("client cancellation", err)
				}
			case <-ctx.Done():
				t.Fatal(ctx.Err())
			}
			seenRouter, seenPhysical := map[string]bool{}, map[string]bool{}
			for range count + 1 {
				select {
				case e := <-events:
					want := routing.Success
					if e.RequestID == "r:1000" {
						want = routing.ClientCancel
					}
					if seenRouter[e.RequestID] || e.CompleteError != nil || !e.Reserved || !e.Outcome.Attempted || e.Outcome.Kind != want || (want == routing.ClientCancel && e.Completion.Eligible) {
						t.Fatal("router terminal", e)
					}
					seenRouter[e.RequestID] = true
				case <-ctx.Done():
					t.Fatal("missing router terminal", ctx.Err())
				}
				select {
				case e := <-physical:
					want := "success"
					if e.RequestID == "r:1000" {
						want = "client_cancel"
					}
					if seenPhysical[e.RequestID] || e.RunID != "r" || e.Outcome != want ||
						(e.ReplicaID != "a" && e.ReplicaID != "b") || e.StartOffsetNS == nil ||
						e.QueueDurationNS == nil || e.ServiceDurationNS == nil {
						t.Fatal("physical replay/outcome/identity/stage", e)
					}
					seenPhysical[e.RequestID] = true
				case <-ctx.Done():
					t.Fatal("missing physical terminal", ctx.Err())
				}
			}
			for id := range seenRouter {
				if !seenPhysical[id] {
					t.Fatal("missing physical attempt", id)
				}
			}
			for _, p := range pools {
				if err := p.Close(ctx); err != nil {
					t.Fatal(err)
				}
				if s := p.Snapshot(); s.Assigned != 0 || s.Executing != 0 || s.Queued != 0 {
					t.Fatal("pool leak", s)
				}
			}
			if b.Snapshot().Inflight != 0 || len(events) != 0 || len(physical) != 0 {
				t.Fatal("accounting did not drain exactly once")
			}
		})
	}
}
