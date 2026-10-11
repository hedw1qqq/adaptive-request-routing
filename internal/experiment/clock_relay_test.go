package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const relayTestToken = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

func relayTestContext(t *testing.T) context.Context {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	t.Cleanup(cancel)
	return ctx
}
func relayRequest(t *testing.T, ctx context.Context, client *http.Client, method, url, token, body string) (int, []byte) {
	t.Helper()
	r, err := http.NewRequestWithContext(ctx, method, url, strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	r.Header.Set("Authorization", "Bearer "+token)
	r.Header.Set("Content-Type", "application/json")
	response, err := client.Do(r)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(response.Body, 4097))
	if err != nil {
		t.Fatal(err)
	}
	return response.StatusCode, raw
}

func TestClockRelayRejectsInvalidConfiguration(t *testing.T) {
	for _, mode := range []string{"deadline", "token", "run", "canceled"} {
		t.Run(mode, func(t *testing.T) {
			ctx := relayTestContext(t)
			run, token := streamRun, relayTestToken
			switch mode {
			case "deadline":
				ctx = context.Background()
			case "token":
				token = "not-a-token"
			case "run":
				run = ""
			case "canceled":
				c, stop := context.WithCancel(ctx)
				stop()
				ctx = c
			}
			if _, err := NewClockRelay(ctx, run, token); !errors.Is(err, ErrClockRelay) {
				t.Fatal(err)
			}
		})
	}
}

func TestClockRelayStrictBoundary(t *testing.T) {
	r, err := NewClockRelay(relayTestContext(t), streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	probe := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1}`, streamRun)
	for _, mode := range []string{"token", "query", "method", "type", "case", "missing", "null", "foreign", "order", "oversize", "cross-route"} {
		t.Run(mode, func(t *testing.T) {
			method, path, token, body := http.MethodPost, "/clock/v1/probe", relayTestToken, probe
			want := 400
			switch mode {
			case "token":
				token = "wrong"
				want = 401
			case "query":
				path += "?secret=forbidden"
				want = 404
			case "method":
				method = http.MethodGet
				want = 405
			case "type":
				want = 415
			case "case":
				body = strings.Replace(probe, "sent_unix_ms", "SENT_UNIX_MS", 1)
			case "missing":
				body = strings.Replace(probe, `,"sent_unix_ms":1`, "", 1)
			case "null":
				body = strings.Replace(probe, `:1}`, `:null}`, 1)
			case "foreign":
				body = strings.Replace(probe, streamRun, "other_run", 1)
			case "order":
				body = strings.Replace(probe, "p0", "p1", 1)
				want = 409
			case "oversize":
				body = strings.Repeat("x", 4097)
			case "cross-route":
				path = "/relay/v1/next"
				want = 404
			}
			req := httptest.NewRequest(method, path, strings.NewReader(body))
			req.Header.Set("Authorization", "Bearer "+token)
			req.Header.Set("Content-Type", "application/json")
			if mode == "type" {
				req.Header.Set("Content-Type", "text/plain")
			}
			w := httptest.NewRecorder()
			r.ProbeHandler().ServeHTTP(w, req)
			if w.Code != want || strings.Contains(w.Body.String(), relayTestToken) {
				t.Fatal(mode, w.Code, w.Body.String())
			}
		})
	}
}

func TestClockRelayInvalidUTF8DoesNotReserveProbe(t *testing.T) {
	run := "replacement_\ufffd"
	r, err := NewClockRelay(relayTestContext(t), run, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	body := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1}`, run)
	body = strings.Replace(body, "\ufffd", string([]byte{0xff}), 1)
	request := httptest.NewRequest(http.MethodPost, "/clock/v1/probe", strings.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+relayTestToken)
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	r.ProbeHandler().ServeHTTP(response, request)
	if response.Code != http.StatusBadRequest {
		t.Fatalf("invalid UTF-8 status=%d", response.Code)
	}
	ready := httptest.NewRequest(http.MethodGet, "/relay/v1/ready", nil)
	ready.Header.Set("Authorization", "Bearer "+relayTestToken)
	state := httptest.NewRecorder()
	r.ControlHandler().ServeHTTP(state, ready)
	var decoded struct {
		Ready bool `json:"ready"`
	}
	if json.Unmarshal(state.Body.Bytes(), &decoded) != nil || state.Code != 200 || !decoded.Ready {
		t.Fatalf("invalid bytes consumed a probe: %d %s", state.Code, state.Body.String())
	}
}

func TestClockRelayHTTPBinding(t *testing.T) {
	ctx := relayTestContext(t)
	r, err := NewClockRelay(ctx, streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	probe, control := httptest.NewServer(r.ProbeHandler()), httptest.NewServer(r.ControlHandler())
	defer probe.Close()
	defer control.Close()
	clock, err := NewProducerClock(streamRun, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	forwarded := make(chan error, 1)
	go func() { forwarded <- RunClockForwarder(ctx, control.URL, streamRun, relayTestToken, clock) }()
	client := &http.Client{Timeout: 2 * time.Second}
	defer client.CloseIdleConnections()
	samples := make([]ProducerProbe, 0, 3)
	for i := 0; i < 3; i++ {
		sent := time.Now().UnixMilli()
		body := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p%d","sent_unix_ms":%d}`, streamRun, i, sent)
		status, raw := relayRequest(t, ctx, client, http.MethodPost, probe.URL+"/clock/v1/probe", relayTestToken, body)
		received := time.Now().UnixMilli()
		var ack map[string]any
		if err := json.Unmarshal(raw, &ack); err != nil {
			t.Fatal(err)
		}
		if status != 200 || ack["acknowledged"] != true || ack["probe_id"] != fmt.Sprintf("p%d", i) || ack["run_id"] != streamRun || ack["sent_unix_ms"] != float64(sent) {
			t.Fatal(status, string(raw))
		}
		samples = append(samples, ProducerProbe{fmt.Sprintf("p%d", i), sent, received})
	}
	if err := <-forwarded; err != nil {
		t.Fatal(err)
	}
	now := time.Now()
	source := ProducerAnchor{1, 2, "producer_anchor", streamRun, "work", 0, now.UnixMilli(), now.UnixMilli(), samples}
	binding, err := clock.Bind(source, time.Now(), 0)
	if err != nil || len(binding.HostProbes) != 3 || binding.H1Eligible || binding.H2Eligible || binding.ClockErrorBoundNS != nil || binding.Anchor.Uncertainty != nil {
		t.Fatal(binding, err)
	}
	status, _ := relayRequest(t, ctx, client, http.MethodPost, probe.URL+"/clock/v1/probe", relayTestToken, fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p2","sent_unix_ms":%d}`, streamRun, now.UnixMilli()))
	if status != 409 {
		t.Fatal("replayed successful probe accepted", status)
	}
}

func TestClockRelayCloseJoinsOutstandingProbe(t *testing.T) {
	ctx := relayTestContext(t)
	r, err := NewClockRelay(ctx, streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	probe, control := httptest.NewServer(r.ProbeHandler()), httptest.NewServer(r.ControlHandler())
	defer probe.Close()
	defer control.Close()
	defer r.Close()
	requestDone := make(chan int, 1)
	go func() {
		req, _ := http.NewRequestWithContext(ctx, http.MethodPost, probe.URL+"/clock/v1/probe", strings.NewReader(fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1}`, streamRun)))
		req.Header.Set("Authorization", "Bearer "+relayTestToken)
		req.Header.Set("Content-Type", "application/json")
		res, err := http.DefaultClient.Do(req)
		if err != nil {
			requestDone <- 0
			return
		}
		defer res.Body.Close()
		_, _ = io.Copy(io.Discard, res.Body)
		requestDone <- res.StatusCode
	}()
	status, _ := relayRequest(t, ctx, http.DefaultClient, http.MethodGet, control.URL+"/relay/v1/next", relayTestToken, "")
	if status != 200 {
		t.Fatal(status)
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	select {
	case status := <-requestDone:
		if status != 410 {
			t.Fatal("closed relay ACKed probe", status)
		}
	case <-ctx.Done():
		t.Fatal("probe leaked")
	}
	status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1,"acknowledged":true}`, streamRun))
	if status != 410 {
		t.Fatal("stale ACK accepted", status)
	}
}

func TestClockForwarderRejectsUnownedOriginAndBadOffers(t *testing.T) {
	for _, mode := range []string{"external", "foreign", "order", "malformed", "redirect"} {
		t.Run(mode, func(t *testing.T) {
			ctx := relayTestContext(t)
			clock, _ := NewProducerClock(streamRun, time.Now())
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if mode == "redirect" {
					http.Redirect(w, r, "http://127.0.0.1:1/relay/v1/next", 302)
					return
				}
				body := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1}`, streamRun)
				if mode == "foreign" {
					body = strings.Replace(body, streamRun, "foreign_run", 1)
				}
				if mode == "order" {
					body = strings.Replace(body, "p0", "p1", 1)
				}
				if mode == "malformed" {
					body = `{"probe_id":"p0"}`
				}
				w.Header().Set("Content-Type", "application/json")
				_, _ = io.WriteString(w, body)
			}))
			defer server.Close()
			origin := server.URL
			if mode == "external" {
				origin = "http://192.0.2.1:9083"
			}
			if err := RunClockForwarder(ctx, origin, streamRun, relayTestToken, clock); !errors.Is(err, ErrClockRelay) {
				t.Fatal(err)
			}
		})
	}
}

type blockedRelayReply struct {
	header           http.Header
	entered, release chan struct{}
}

func (w *blockedRelayReply) Header() http.Header { return w.header }
func (w *blockedRelayReply) WriteHeader(int)     {}
func (w *blockedRelayReply) Write(p []byte) (int, error) {
	close(w.entered)
	<-w.release
	return len(p), nil
}

func TestClockRelayCloseJoinsRejectedResponseIO(t *testing.T) {
	r, err := NewClockRelay(relayTestContext(t), streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	w := &blockedRelayReply{make(http.Header), make(chan struct{}), make(chan struct{})}
	req := httptest.NewRequest(http.MethodPost, "/clock/v1/probe", strings.NewReader("{}"))
	done := make(chan struct{})
	go func() { r.ProbeHandler().ServeHTTP(w, req); close(done) }()
	<-w.entered
	closed := make(chan error, 1)
	go func() { closed <- r.Close() }()
	select {
	case err := <-closed:
		close(w.release)
		<-done
		t.Fatal("Close returned before admitted handler joined", err)
	case <-time.After(50 * time.Millisecond):
	}
	close(w.release)
	<-done
	if err := <-closed; err != nil {
		t.Fatal(err)
	}
}

func TestClockRelayReadyIsAuthenticatedAndIsolated(t *testing.T) {
	r, err := NewClockRelay(relayTestContext(t), streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	for _, control := range []bool{false, true} {
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodGet, "/relay/v1/ready", nil)
		req.Header.Set("Authorization", "Bearer "+relayTestToken)
		h := r.ProbeHandler()
		want := 404
		if control {
			h = r.ControlHandler()
			want = 200
		}
		h.ServeHTTP(w, req)
		if w.Code != want {
			t.Fatal(w.Code, want)
		}
		if control {
			var m map[string]any
			if err := json.Unmarshal(w.Body.Bytes(), &m); err != nil || len(m) != 4 || m["run_id"] != streamRun || m["ready"] != true {
				t.Fatal(m, err)
			}
		}
	}
}

func TestClockRelayControlLedgerAndExpiredACK(t *testing.T) {
	for _, expired := range []bool{false, true} {
		t.Run(fmt.Sprint(expired), func(t *testing.T) {
			ctx := relayTestContext(t)
			relay, err := NewClockRelay(ctx, streamRun, relayTestToken)
			if err != nil {
				t.Fatal(err)
			}
			defer relay.Close()
			probe, control := httptest.NewServer(relay.ProbeHandler()), httptest.NewServer(relay.ControlHandler())
			defer probe.Close()
			defer control.Close()
			ack := fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1,"acknowledged":true}`, streamRun)
			status, _ := relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, ack)
			if status != 409 {
				t.Fatal("unissued ACK accepted", status)
			}
			producerCtx, cancel := context.WithCancel(ctx)
			defer cancel()
			producerDone := make(chan int, 1)
			go func() {
				req, _ := http.NewRequestWithContext(producerCtx, http.MethodPost, probe.URL+"/clock/v1/probe", strings.NewReader(fmt.Sprintf(`{"schema_version":1,"protocol_version":2,"run_id":%q,"probe_id":"p0","sent_unix_ms":1}`, streamRun)))
				req.Header.Set("Authorization", "Bearer "+relayTestToken)
				req.Header.Set("Content-Type", "application/json")
				res, err := http.DefaultClient.Do(req)
				if err != nil {
					producerDone <- 0
					return
				}
				defer res.Body.Close()
				_, _ = io.Copy(io.Discard, res.Body)
				producerDone <- res.StatusCode
			}()
			status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodGet, control.URL+"/relay/v1/next", relayTestToken, "")
			if status != 200 {
				t.Fatal(status)
			}
			if expired {
				cancel()
				<-producerDone
				select {
				case <-relay.ctx.Done():
				case <-ctx.Done():
					t.Fatal("expired probe did not terminate relay")
				}
				status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, ack)
				if status != 410 {
					t.Fatal("expired ACK accepted", status)
				}
				return
			}
			for _, bad := range []string{strings.Replace(ack, `:1,"acknowledged"`, `:2,"acknowledged"`, 1), strings.Replace(ack, `:true}`, `:false}`, 1)} {
				status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, bad)
				if status != 409 {
					t.Fatal("mismatched ACK accepted", status)
				}
			}
			status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, ack)
			if status != 204 {
				t.Fatal(status)
			}
			if status = <-producerDone; status != 200 {
				t.Fatal(status)
			}
			status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodPost, control.URL+"/relay/v1/ack", relayTestToken, ack)
			if status != 409 {
				t.Fatal("duplicate ACK accepted", status)
			}
			status, _ = relayRequest(t, ctx, http.DefaultClient, http.MethodGet, control.URL+"/relay/v1/next", relayTestToken, "")
			if status != 204 {
				t.Fatal("offer replayed", status)
			}
		})
	}
}

func TestClockRelayConcurrentPullIsBounded(t *testing.T) {
	r, err := NewClockRelay(relayTestContext(t), streamRun, relayTestToken)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	start := make(chan struct{})
	done := make(chan int, 2)
	for range 2 {
		go func() {
			req := httptest.NewRequest(http.MethodGet, "/relay/v1/next", nil)
			req.Header.Set("Authorization", "Bearer "+relayTestToken)
			w := httptest.NewRecorder()
			<-start
			r.ControlHandler().ServeHTTP(w, req)
			done <- w.Code
		}()
	}
	close(start)
	a, b := <-done, <-done
	if !(a == 204 && b == 409 || a == 409 && b == 204) {
		t.Fatal("concurrent host observers admitted", a, b)
	}
}

func TestClockForwarderEmptyPollRateIsBounded(t *testing.T) {
	var requests atomic.Int64
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { requests.Add(1); w.WriteHeader(204) }))
	defer server.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 80*time.Millisecond)
	defer cancel()
	clock, _ := NewProducerClock(streamRun, time.Now())
	err := RunClockForwarder(ctx, server.URL, streamRun, relayTestToken, clock)
	if !errors.Is(err, context.DeadlineExceeded) || requests.Load() != 1 {
		t.Fatal("empty endpoint created busy loop", requests.Load(), err)
	}
}
