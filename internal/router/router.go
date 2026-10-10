// Package router adapts the public reservation API to one-attempt HTTP traffic.
package router

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

// Accounting has the public library's types and semantics. A health adapter may
// serialize these operations with its transitions; it must never perform IO here.
type Accounting interface {
	Pick() (*routing.Lease, error)
	Complete(*routing.Lease, routing.Outcome) (routing.Completion, error)
	Snapshot() routing.Snapshot
}

type Endpoint struct {
	ID  routing.ReplicaID
	URL string
}
type Config struct {
	RunID                     string
	Endpoints                 []Endpoint
	Deadline, DialTimeout     time.Duration
	MaxInflight, RequestLimit int
	WorkloadProfile           string
	ResponseBytes             int
}
type Terminal struct {
	RunID, RequestID      string
	ReplicaID             routing.ReplicaID
	Outcome               routing.Outcome
	Completion            routing.Completion
	CompleteError         error
	Status                int
	UpstreamDuration      time.Duration
	Reserved              bool
	Decision              routing.Decision
	StartedAt, TerminalAt time.Time
}
type Options struct {
	// Transport is an internal test seam. Production uses the shared transport.
	Transport http.RoundTripper
	// OnTerminal receives an immutable value outside accounting locks. The
	// production observer must enqueue without waiting for IO or queue capacity.
	OnTerminal func(Terminal)
}
type Router struct {
	config     Config
	accounting Accounting
	urls       map[routing.ReplicaID]string
	transport  http.RoundTripper
	terminal   func(Terminal)
	handler    http.Handler
}

func New(c Config, accounting Accounting, options Options) (*Router, error) {
	if accounting == nil || strings.TrimSpace(c.RunID) == "" || utf8.RuneCountInString(c.RunID) > 64 || c.Deadline <= 0 || c.DialTimeout <= 0 || c.MaxInflight < 1 || c.RequestLimit < 1 || c.RequestLimit > 4096 || (c.WorkloadProfile != "delay" && c.WorkloadProfile != "cpu") || c.ResponseBytes < 1 || c.ResponseBytes > 4096 {
		return nil, errors.New("invalid router config")
	}
	snapshot := accounting.Snapshot()
	if snapshot.Closed || len(c.Endpoints) == 0 || len(c.Endpoints) != len(snapshot.Replicas) {
		return nil, errors.New("router endpoint membership mismatch")
	}
	ids := make(map[routing.ReplicaID]bool, len(snapshot.Replicas))
	for _, row := range snapshot.Replicas {
		ids[row.ID] = true
	}
	urls := make(map[routing.ReplicaID]string, len(c.Endpoints))
	seenURL := make(map[string]bool, len(c.Endpoints))
	for _, e := range c.Endpoints {
		u, err := url.Parse(e.URL)
		if err != nil || u.Scheme != "http" || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || u.Opaque != "" || !ids[e.ID] || utf8.RuneCountInString(string(e.ID)) > 64 {
			return nil, errors.New("invalid router endpoint")
		}
		base := strings.TrimRight(u.String(), "/")
		if _, exists := urls[e.ID]; exists || seenURL[base] {
			return nil, errors.New("duplicate router endpoint")
		}
		urls[e.ID] = base + "/v1/work"
		seenURL[base] = true
	}
	// Snapshot configuration is copied. No caller-owned slice remains live.
	c.Endpoints = append([]Endpoint(nil), c.Endpoints...)
	r := &Router{config: c, accounting: accounting, urls: urls, transport: options.Transport, terminal: options.OnTerminal}
	if r.transport == nil {
		r.transport = &http.Transport{DialContext: (&net.Dialer{Timeout: c.DialTimeout, KeepAlive: 30 * time.Second}).DialContext, ForceAttemptHTTP2: false, DisableCompression: true, MaxConnsPerHost: c.MaxInflight, MaxIdleConnsPerHost: c.MaxInflight, MaxIdleConns: c.MaxInflight, IdleConnTimeout: 30 * time.Second, MaxResponseHeaderBytes: 16384}
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/work", r.work)
	r.handler = mux
	return r, nil
}
func (r *Router) ServeHTTP(w http.ResponseWriter, request *http.Request) {
	r.handler.ServeHTTP(w, request)
}
func (r *Router) CloseIdleConnections() {
	if closer, ok := r.transport.(interface{ CloseIdleConnections() }); ok {
		closer.CloseIdleConnections()
	}
}
func (r *Router) AdminHandler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, req *http.Request) { _, _ = io.WriteString(w, "ok\n") })
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, req *http.Request) {
		s := r.accounting.Snapshot()
		ready := false
		for _, row := range s.Replicas {
			ready = ready || row.Available
		}
		if s.Closed || !ready {
			w.WriteHeader(503)
			_, _ = io.WriteString(w, "not ready\n")
			return
		}
		_, _ = io.WriteString(w, "ready\n")
	})
	return mux
}
func jsonResponse(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
func failure(code, request string, replica routing.ReplicaID) contracts.ErrorResponse {
	v := contracts.ErrorResponse{SchemaVersion: 1, ErrorCode: code}
	if request != "" {
		v.RequestID = &request
	}
	if replica != "" {
		id := string(replica)
		v.ReplicaID = &id
	}
	return v
}
func (r *Router) work(w http.ResponseWriter, request *http.Request) {
	contentType, _, err := mime.ParseMediaType(request.Header.Get("Content-Type"))
	if err != nil || contentType != "application/json" {
		jsonResponse(w, 400, failure("invalid_request", "", ""))
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, request.Body, int64(r.config.RequestLimit)))
	if err != nil {
		var large *http.MaxBytesError
		if errors.As(err, &large) {
			jsonResponse(w, 413, failure("request_too_large", "", ""))
		} else {
			jsonResponse(w, 400, failure("invalid_request", "", ""))
		}
		return
	}
	var work contracts.WorkRequest
	if err := contracts.DecodeStrict(body, &work); err != nil || work.Validate() != nil || work.RunID != r.config.RunID {
		jsonResponse(w, 400, failure("invalid_request", "", ""))
		return
	}
	ctx, cancel := context.WithTimeout(request.Context(), r.config.Deadline)
	defer cancel()
	status, value := r.execute(ctx, work, body)
	jsonResponse(w, status, value)
}
func (r *Router) execute(ctx context.Context, work contracts.WorkRequest, body []byte) (status int, value any) {
	event := Terminal{RunID: work.RunID, RequestID: work.RequestID, Outcome: routing.Outcome{Kind: routing.NotSent}, StartedAt: time.Now()}
	// Completed before client writes, even when that write blocks or fails.
	defer func() {
		if event.TerminalAt.IsZero() {
			event.TerminalAt = time.Now()
		}
		event.Status = status
		if r.terminal != nil {
			r.terminal(event)
		}
	}()
	if ctx.Err() != nil {
		if errors.Is(ctx.Err(), context.Canceled) {
			event.Outcome.Kind = routing.ClientCancel
		}
		return unsentContextError(ctx, work.RequestID, "")
	}
	lease, err := r.accounting.Pick()
	if err != nil {
		code := "internal_error"
		status = 502
		switch {
		case errors.Is(err, routing.ErrOverloaded):
			code = "router_overload"
			status = 503
		case errors.Is(err, routing.ErrNoHealthy) || errors.Is(err, routing.ErrClosed):
			code = "no_healthy"
			status = 503
		}
		event.Outcome.Kind = routing.OutcomeKind(code)
		return status, failure(code, work.RequestID, "")
	}
	event.ReplicaID = lease.ReplicaID()
	event.Reserved, event.Decision = true, lease.Decision()
	defer func() {
		event.Completion, event.CompleteError = r.accounting.Complete(lease, event.Outcome)
		if event.CompleteError == nil {
			event.TerminalAt = event.Decision.At.Add(event.Completion.FeedbackDuration)
		}
		if event.CompleteError != nil {
			status = 502
			value = failure("internal_error", work.RequestID, event.ReplicaID)
		}
	}()
	if ctx.Err() != nil {
		return unsentContextError(ctx, work.RequestID, event.ReplicaID)
	}
	// Wrapping the reader disables automatic GetBody creation. No idempotency
	// headers, client redirects, retries or alternate-target fallback exist.
	upstream, err := http.NewRequestWithContext(ctx, "POST", r.urls[event.ReplicaID], io.NopCloser(bytes.NewReader(body)))
	if err != nil {
		return 502, failure("not_sent", work.RequestID, event.ReplicaID)
	}
	upstream.ContentLength = int64(len(body))
	upstream.Header.Set("Content-Type", "application/json")
	event.Outcome.Attempted = true
	started := time.Now()
	response, err := r.transport.RoundTrip(upstream)
	if err != nil {
		event.UpstreamDuration = time.Since(started)
		if response != nil && response.Body != nil {
			_ = response.Body.Close()
		}
		return terminalError(ctx, &event, work.RequestID, err)
	}
	if response == nil || response.Body == nil {
		event.UpstreamDuration = time.Since(started)
		event.Outcome.Kind = routing.InvalidResponse
		return 502, failure("invalid_response", work.RequestID, event.ReplicaID)
	}
	data, readErr := io.ReadAll(io.LimitReader(response.Body, 32769))
	closeErr := response.Body.Close()
	event.UpstreamDuration = time.Since(started)
	if readErr != nil || closeErr != nil {
		return terminalError(ctx, &event, work.RequestID, errors.Join(readErr, closeErr))
	}
	if ctx.Err() != nil {
		return terminalError(ctx, &event, work.RequestID, ctx.Err())
	}
	media, _, mediaErr := mime.ParseMediaType(response.Header.Get("Content-Type"))
	if len(data) > 32768 || mediaErr != nil || media != "application/json" {
		event.Outcome.Kind = routing.InvalidResponse
		return 502, failure("invalid_response", work.RequestID, event.ReplicaID)
	}
	if response.StatusCode == 200 {
		var reply contracts.WorkResponse
		if err := contracts.DecodeStrict(data, &reply); err != nil || reply.SchemaVersion != 1 || reply.RunID != work.RunID || reply.RequestID != work.RequestID || reply.ReplicaID != string(event.ReplicaID) || !r.validResult(reply.Result) {
			event.Outcome.Kind = routing.InvalidResponse
			return 502, failure("invalid_response", work.RequestID, event.ReplicaID)
		}
		event.Outcome.Kind = routing.Success
		return 200, reply
	}
	var reply contracts.ErrorResponse
	if err := contracts.DecodeStrict(data, &reply); err != nil || reply.SchemaVersion != 1 || reply.RequestID == nil || *reply.RequestID != work.RequestID || reply.ReplicaID == nil || *reply.ReplicaID != string(event.ReplicaID) {
		event.Outcome.Kind = routing.InvalidResponse
		return 502, failure("invalid_response", work.RequestID, event.ReplicaID)
	}
	switch {
	case response.StatusCode == 503 && reply.ErrorCode == "queue_full":
		event.Outcome.Kind = routing.QueueFull
		return 503, reply
	case response.StatusCode == 503 && reply.ErrorCode == "unavailable":
		event.Outcome.Kind = routing.UpstreamFailure
		return 503, reply
	case response.StatusCode == 500 && reply.ErrorCode == "upstream_5xx":
		event.Outcome.Kind = routing.UpstreamFailure
		return 500, reply
	case response.StatusCode == 504 && reply.ErrorCode == "deadline":
		event.Outcome.Kind = routing.Deadline
		return 504, reply
	case response.StatusCode == 502 && reply.ErrorCode == "internal_error":
		event.Outcome.Kind = routing.UpstreamFailure
		return 502, reply
	default:
		event.Outcome.Kind = routing.InvalidResponse
		return 502, failure("invalid_response", work.RequestID, event.ReplicaID)
	}
}

func unsentContextError(ctx context.Context, request string, replica routing.ReplicaID) (int, any) {
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return 504, failure("deadline", request, replica)
	}
	return 502, failure("client_cancel", request, replica)
}
func terminalError(ctx context.Context, event *Terminal, request string, err error) (int, any) {
	status := 502
	code := "transport_error"
	event.Outcome.Kind = routing.TransportError
	if errors.Is(ctx.Err(), context.Canceled) {
		code = "client_cancel"
		event.Outcome.Kind = routing.ClientCancel
	} else if errors.Is(ctx.Err(), context.DeadlineExceeded) || errors.Is(err, context.DeadlineExceeded) {
		status = 504
		code = "deadline"
		event.Outcome.Kind = routing.Deadline
	}
	return status, failure(code, request, event.ReplicaID)
}
func (r *Router) validResult(value string) bool {
	if r.config.WorkloadProfile == "delay" {
		return value == strings.Repeat("x", r.config.ResponseBytes)
	}
	if len(value) != 16 {
		return false
	}
	for _, char := range value {
		if !(char >= '0' && char <= '9' || char >= 'a' && char <= 'f') {
			return false
		}
	}
	return true
}
