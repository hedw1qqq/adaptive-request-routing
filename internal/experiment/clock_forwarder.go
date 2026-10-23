package experiment

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"mime"
	"net"
	"net/http"
	"net/url"
	"time"
)

// RunClockForwarder processes the three original producer probes in the host
// clock domain. Empty pulls are polling, never retries of a delivered exchange.
// Caller owns the clock, verified relay origin and monitoring/teardown of both.
func RunClockForwarder(ctx context.Context, origin, run, token string, clock *ProducerClock) error {
	_, deadline := ctx.Deadline()
	if !deadline || ctx.Err() != nil || clock == nil || clock.runID != run || !validControlID(run) || !validRelayToken(token) {
		return ErrClockRelay
	}
	origin, err := controlOrigin(origin)
	if err != nil {
		return ErrClockRelay
	}
	u, _ := url.Parse(origin)
	ip := net.ParseIP(u.Hostname())
	if ip == nil || !ip.IsLoopback() {
		return ErrClockRelay
	}
	transport := &http.Transport{Proxy: nil, DisableKeepAlives: true, MaxConnsPerHost: 1, ResponseHeaderTimeout: time.Second}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	request := func(method, path string, body []byte) (int, []byte, error) {
		req, err := http.NewRequestWithContext(ctx, method, origin+path, bytes.NewReader(body))
		if err != nil {
			return 0, nil, ErrClockRelay
		}
		req.Header.Set("Authorization", "Bearer "+token)
		if method == http.MethodPost {
			req.Header.Set("Content-Type", "application/json")
		}
		res, err := client.Do(req)
		if err != nil {
			return 0, nil, errors.Join(ErrClockRelay, ctx.Err())
		}
		defer res.Body.Close()
		raw, err := io.ReadAll(io.LimitReader(res.Body, maxClockBytes+1))
		if err != nil || len(raw) > maxClockBytes {
			return 0, nil, ErrClockRelay
		}
		if res.StatusCode == 200 {
			mt, _, err := mime.ParseMediaType(res.Header.Get("Content-Type"))
			if err != nil || mt != "application/json" {
				return 0, nil, ErrClockRelay
			}
		}
		return res.StatusCode, raw, nil
	}
	for i := 0; i < 3; i++ {
		var raw []byte
		for {
			pullStarted := time.Now()
			status, body, err := request(http.MethodGet, "/relay/v1/next", nil)
			if err != nil {
				return err
			}
			if status == 204 && len(body) == 0 {
				if ctx.Err() != nil {
					return errors.Join(ErrClockRelay, ctx.Err())
				}
				// A verified peer normally holds the empty pull for250ms. Bound
				// polling even if a broken endpoint returns empty immediately.
				if remaining := 250*time.Millisecond - time.Since(pullStarted); remaining > 0 {
					timer := time.NewTimer(remaining)
					select {
					case <-timer.C:
					case <-ctx.Done():
						timer.Stop()
						return errors.Join(ErrClockRelay, ctx.Err())
					}
				}
				continue
			}
			if status != 200 {
				return ErrClockRelay
			}
			raw = body
			break
		}
		p, err := decodeRelayProbe(raw, run, clock.monotonicSource)
		if err != nil || p.ProbeID != fmt.Sprintf("p%d", i) {
			return ErrClockRelay
		}
		path := "/clock/v1/probe"
		if clock.monotonicSource {
			path = "/clock/v1/monotonic-probe"
		}
		probeRequest, _ := http.NewRequestWithContext(ctx, http.MethodPost, "http://127.0.0.1"+path, bytes.NewReader(raw))
		probeRequest.Header.Set("Content-Type", "application/json")
		writer := &clockRelayReply{header: make(http.Header)}
		clock.ServeHTTP(writer, probeRequest)
		ack, err := decodeRelayACK(writer.body.Bytes(), clock.monotonicSource)
		if writer.status != 200 || writer.err != nil || err != nil || !ack.matches(p) {
			return ErrClockRelay
		}
		status, body, err := request(http.MethodPost, "/relay/v1/ack", writer.body.Bytes())
		if err != nil {
			return err
		}
		if status != 204 || len(body) != 0 {
			return ErrClockRelay
		}
	}
	if ctx.Err() != nil {
		return errors.Join(ErrClockRelay, ctx.Err())
	}
	return nil
}

// Bounded in-memory HTTP adapter; it never invents clock values or ACK fields.
type clockRelayReply struct {
	header http.Header
	status int
	body   bytes.Buffer
	err    error
}

func (w *clockRelayReply) Header() http.Header { return w.header }
func (w *clockRelayReply) WriteHeader(status int) {
	if w.status == 0 {
		w.status = status
	}
}
func (w *clockRelayReply) Write(p []byte) (int, error) {
	if w.status == 0 {
		w.status = 200
	}
	if w.err != nil {
		return 0, w.err
	}
	if len(p) > maxClockBytes-w.body.Len() {
		w.err = ErrClockRelay
		return 0, w.err
	}
	return w.body.Write(p)
}
