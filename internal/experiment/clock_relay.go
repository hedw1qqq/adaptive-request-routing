package experiment

import (
	"context"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"sync"
	"time"
	"unicode/utf8"
)

var ErrClockRelay = errors.New("clock relay: invalid or failed exchange")

type relayProbe struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	RunID           string `json:"run_id"`
	ProbeID         string `json:"probe_id"`
	SentUnixMS      int64  `json:"sent_unix_ms"`
	epoch           string
	sentNS          int64
}

func (relayProbe) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "run_id", "probe_id", "sent_unix_ms"}
}
func (p relayProbe) valid(run string) bool {
	return p.SchemaVersion == 1 && p.ProtocolVersion == 2 && p.RunID == run && (p.ProbeID == "p0" || p.ProbeID == "p1" || p.ProbeID == "p2") && p.SentUnixMS >= 0 && p.SentUnixMS <= 9007199254740991
}

type relayACK struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	RunID           string `json:"run_id"`
	ProbeID         string `json:"probe_id"`
	SentUnixMS      int64  `json:"sent_unix_ms"`
	Acknowledged    bool   `json:"acknowledged"`
	epoch           string
	sentNS          int64
}

func (relayACK) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "run_id", "probe_id", "sent_unix_ms", "acknowledged"}
}
func (a relayACK) matches(p relayProbe) bool {
	return a.Acknowledged && a.SchemaVersion == p.SchemaVersion && a.ProtocolVersion == p.ProtocolVersion && a.RunID == p.RunID && a.ProbeID == p.ProbeID && a.SentUnixMS == p.SentUnixMS && a.epoch == p.epoch && a.sentNS == p.sentNS
}

type relayOffer struct {
	probe             relayProbe
	raw               []byte
	ack               chan []byte
	issued, delivered bool // relay mutex
}

// ClockRelay only transports three setup exchanges. It owns no clock samples,
// listener, container or daemon. HTTP owners must bound request-body/write IO.
type ClockRelay struct {
	mu              sync.Mutex
	ctx             context.Context
	cancel          context.CancelFunc
	run, token      string
	next            int
	pending         *relayOffer
	offers          chan *relayOffer
	pulling, closed bool
	handlers        sync.WaitGroup
	monotonicSource bool
	monotonicEpoch  string
	lastSentNS      int64
}

func validRelayToken(token string) bool {
	decoded, err := hex.DecodeString(token)
	return err == nil && len(token) == 64 && len(decoded) == 32
}
func NewClockRelay(parent context.Context, run, token string) (*ClockRelay, error) {
	_, deadline := parent.Deadline()
	if !deadline || parent.Err() != nil || !validControlID(run) || !validRelayToken(token) {
		return nil, ErrClockRelay
	}
	ctx, cancel := context.WithCancel(parent)
	return &ClockRelay{ctx: ctx, cancel: cancel, run: run, token: token, offers: make(chan *relayOffer, 1)}, nil
}
func NewMonotonicClockRelay(parent context.Context, run, token string) (*ClockRelay, error) {
	r, err := NewClockRelay(parent, run, token)
	if err != nil {
		return nil, err
	}
	r.monotonicSource = true
	return r, nil
}
func (c *ClockRelay) ProbeHandler() http.Handler   { return http.HandlerFunc(c.probe) }
func (c *ClockRelay) ControlHandler() http.Handler { return http.HandlerFunc(c.control) }
func (c *ClockRelay) enter(w http.ResponseWriter) bool {
	c.mu.Lock()
	if c.closed || c.ctx.Err() != nil {
		c.mu.Unlock()
		http.Error(w, "relay closed", http.StatusGone)
		return false
	}
	c.handlers.Add(1)
	c.mu.Unlock()
	return true
}
func (c *ClockRelay) authorized(w http.ResponseWriter, r *http.Request) bool {
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+c.token)) != 1 {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return false
	}
	return true
}
func relayBody(w http.ResponseWriter, r *http.Request) ([]byte, bool) {
	mt, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || mt != "application/json" {
		http.Error(w, "JSON required", 415)
		return nil, false
	}
	if r.ContentLength > maxClockBytes {
		http.Error(w, "invalid exchange", 400)
		return nil, false
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, maxClockBytes+1))
	if err != nil || len(raw) > maxClockBytes || !utf8.Valid(raw) {
		http.Error(w, "invalid exchange", 400)
		return nil, false
	}
	return raw, true
}

func (c *ClockRelay) probe(w http.ResponseWriter, r *http.Request) {
	if !c.enter(w) {
		return
	}
	defer c.handlers.Done()
	if !c.authorized(w, r) {
		return
	}
	path := "/clock/v1/probe"
	if c.monotonicSource {
		path = "/clock/v1/monotonic-probe"
	}
	if r.URL.Path != path || r.URL.RawQuery != "" || r.URL.ForceQuery {
		http.Error(w, "unknown probe path", 404)
		return
	}
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", "POST")
		http.Error(w, "POST required", 405)
		return
	}
	raw, ok := relayBody(w, r)
	if !ok {
		return
	}
	p, err := decodeRelayProbe(raw, c.run, c.monotonicSource)
	if err != nil {
		http.Error(w, "invalid probe", 400)
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), time.Second)
	defer cancel()
	c.mu.Lock()
	if c.ctx.Err() != nil {
		c.mu.Unlock()
		http.Error(w, "relay closed", 410)
		return
	}
	if c.next >= 3 || p.ProbeID != fmt.Sprintf("p%d", c.next) || c.pending != nil || c.monotonicSource && (c.monotonicEpoch != "" && c.monotonicEpoch != p.epoch || p.sentNS < c.lastSentNS) {
		c.mu.Unlock()
		http.Error(w, "probe unavailable", 409)
		return
	}
	offer := &relayOffer{probe: p, raw: raw, ack: make(chan []byte, 1)}
	c.next++
	if c.monotonicSource {
		c.monotonicEpoch = p.epoch
		c.lastSentNS = p.sentNS
	}
	c.pending = offer
	c.offers <- offer // capacity1, no other offer while pending
	c.mu.Unlock()
	success := false
	defer func() {
		// Publish terminal cancellation before releasing the pending slot. A
		// stale queued offer must never race a new reservation into a full queue.
		if !success {
			c.cancel()
		}
		c.mu.Lock()
		if c.pending == offer {
			c.pending = nil
		}
		c.mu.Unlock()
	}()
	select {
	case ack := <-offer.ack:
		if ctx.Err() != nil || c.ctx.Err() != nil {
			http.Error(w, "probe expired", 410)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		n, err := w.Write(ack)
		success = err == nil && n == len(ack)
	case <-c.ctx.Done():
		http.Error(w, "relay closed", 410)
	case <-ctx.Done():
		http.Error(w, "probe expired", 504)
	}
}

func (c *ClockRelay) control(w http.ResponseWriter, r *http.Request) {
	if !c.enter(w) {
		return
	}
	defer c.handlers.Done()
	if !c.authorized(w, r) {
		return
	}
	if r.URL.RawQuery != "" || r.URL.ForceQuery {
		http.Error(w, "unknown control path", 404)
		return
	}
	switch r.URL.Path {
	case "/relay/v1/ready":
		if r.Method != http.MethodGet {
			w.Header().Set("Allow", "GET")
			http.Error(w, "GET required", 405)
			return
		}
		if r.ContentLength != 0 {
			http.Error(w, "body forbidden", 400)
			return
		}
		c.mu.Lock()
		ready := c.next == 0 && c.pending == nil && c.ctx.Err() == nil
		c.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if c.monotonicSource {
			_ = json.NewEncoder(w).Encode(struct {
				SchemaVersion   int    `json:"schema_version"`
				ProtocolVersion int    `json:"protocol_version"`
				RunID           string `json:"run_id"`
				Ready           bool   `json:"ready"`
				ClockSource     string `json:"clock_source"`
			}{1, 2, c.run, ready, monotonicProducerSource})
			return
		}
		_ = json.NewEncoder(w).Encode(struct {
			SchemaVersion   int    `json:"schema_version"`
			ProtocolVersion int    `json:"protocol_version"`
			RunID           string `json:"run_id"`
			Ready           bool   `json:"ready"`
		}{1, 2, c.run, ready})
	case "/relay/v1/next":
		if r.Method != http.MethodGet {
			w.Header().Set("Allow", "GET")
			http.Error(w, "GET required", 405)
			return
		}
		if r.ContentLength != 0 {
			http.Error(w, "body forbidden", 400)
			return
		}
		c.pull(w, r)
	case "/relay/v1/ack":
		if r.Method != http.MethodPost {
			w.Header().Set("Allow", "POST")
			http.Error(w, "POST required", 405)
			return
		}
		c.ack(w, r)
	default:
		http.Error(w, "unknown control path", 404)
	}
}
func (c *ClockRelay) pull(w http.ResponseWriter, r *http.Request) {
	c.mu.Lock()
	if c.pulling {
		c.mu.Unlock()
		http.Error(w, "pull already active", 409)
		return
	}
	c.pulling = true
	c.mu.Unlock()
	defer func() { c.mu.Lock(); c.pulling = false; c.mu.Unlock() }()
	timer := time.NewTimer(250 * time.Millisecond)
	defer timer.Stop()
	select {
	case offer := <-c.offers:
		c.mu.Lock()
		if c.pending != offer || c.ctx.Err() != nil || offer.issued {
			c.mu.Unlock()
			http.Error(w, "offer expired", 410)
			return
		}
		offer.issued = true
		c.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if n, err := w.Write(offer.raw); err != nil || n != len(offer.raw) {
			c.cancel()
		}
	case <-timer.C:
		w.WriteHeader(204)
	case <-r.Context().Done():
		http.Error(w, "pull canceled", 408)
	case <-c.ctx.Done():
		http.Error(w, "relay closed", 410)
	}
}
func (c *ClockRelay) ack(w http.ResponseWriter, r *http.Request) {
	raw, ok := relayBody(w, r)
	if !ok {
		return
	}
	ack, err := decodeRelayACK(raw, c.monotonicSource)
	if err != nil {
		http.Error(w, "invalid ACK", 400)
		return
	}
	c.mu.Lock()
	if c.ctx.Err() != nil {
		c.mu.Unlock()
		http.Error(w, "relay closed", 410)
		return
	}
	offer := c.pending
	if offer == nil || !offer.issued || offer.delivered || !ack.matches(offer.probe) {
		c.mu.Unlock()
		http.Error(w, "ACK unavailable", 409)
		return
	}
	offer.delivered = true
	offer.ack <- raw
	c.mu.Unlock()
	w.WriteHeader(204)
}

func (c *ClockRelay) Close() error {
	c.mu.Lock()
	c.closed = true
	c.mu.Unlock()
	c.cancel()
	c.handlers.Wait()
	return nil
}
