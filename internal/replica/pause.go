package replica

import (
	"math"
	"net/http"
	"strings"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

type ServiceCommand struct {
	Version   int    `json:"schema_version"`
	RunID     string `json:"run_id"`
	ReplicaID string `json:"replica_id"`
	BootID    string `json:"boot_id"`
	EventID   string `json:"event_id"`
	Sequence  int    `json:"sequence"`
	Action    string `json:"action"`
}

type ServiceAck struct {
	Command ServiceCommand `json:"command"`
	Lower   int64          `json:"lower_ns"`
	Applied int64          `json:"applied_ns"`
	Upper   int64          `json:"upper_ns"`
}

// All fields are protected by Pool.mu. The channel broadcasts transitions.
type serviceGate struct {
	since    time.Time
	excluded time.Duration
	changed  chan struct{}
	history  map[string]ServiceAck
}

func (p *Pool) pausedLocked() bool { return p.gate != nil && !p.gate.since.IsZero() }

func (p *Pool) dispatchLocked() {
	for p.assigned < p.config.Workers && p.queue.Len() > 0 && (!p.pausedLocked() || p.closed) {
		front := p.queue.Front()
		next := p.queue.Remove(front).(*job)
		next.queued = nil
		p.assigned++
		p.ready <- next
	}
}

// Enter and return with the pool lock held. Even a timer that fired before
// pause must obtain permission to complete under the same lock as the ACK.
func (p *Pool) runDelayLocked(j *job) (string, error, time.Time) {
	g := p.gate
	var demand, excludedAtStart time.Duration
	for {
		now := p.now()
		if err := j.ctx.Err(); err != nil {
			return "", err, now
		}
		changed := g.changed
		if p.pausedLocked() {
			if p.closed {
				return "", ErrUnavailable, now
			}
			p.mu.Unlock()
			select {
			case <-j.ctx.Done():
			case <-changed:
			}
			p.mu.Lock()
			continue
		}
		w := p.config.Workload
		if j.result.StartAt.IsZero() {
			j.result.StartAt = now
			j.result.Multiplier = p.state.ServiceMultiplier
			p.executing++
			excludedAtStart = g.excluded
			duration := w.Short
			if j.request.WorkClass == "long" {
				duration = w.Long
			}
			demand = time.Duration(math.Round(float64(duration) * j.result.Multiplier))
		}
		active := now.Sub(j.result.StartAt) - (g.excluded - excludedAtStart)
		if active >= demand {
			return strings.Repeat("x", w.ResponseBytes), nil, now
		}
		timer := time.NewTimer(demand - active)
		p.mu.Unlock()
		select {
		case <-timer.C:
		case <-changed:
		case <-j.ctx.Done():
		}
		timer.Stop()
		p.mu.Lock()
	}
}

func (p *Pool) applyService(c ServiceCommand) (ServiceAck, int) {
	lower := p.now()
	if c.Version != 1 || c.RunID != p.config.RunID || c.ReplicaID != p.config.ID || c.BootID != p.bootID ||
		strings.TrimSpace(c.EventID) == "" || len(c.EventID) > 64 || c.Sequence < 1 || (c.Action != "pause" && c.Action != "resume") {
		return ServiceAck{}, 400
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	g := p.gate
	if previous, ok := g.history[c.EventID]; ok {
		if previous.Command != c {
			return ServiceAck{}, 409
		}
		return previous, 200
	}
	if p.closed || len(g.history) >= 4096 {
		return ServiceAck{}, 503
	}
	if c.Sequence != len(g.history)+1 || (c.Action == "pause") == p.pausedLocked() {
		return ServiceAck{}, 409
	}
	at := p.now()
	if c.Action == "pause" {
		g.since = at
	} else {
		g.excluded += at.Sub(g.since)
		g.since = time.Time{}
		p.dispatchLocked()
	}
	close(g.changed)
	g.changed = make(chan struct{})
	ack := ServiceAck{Command: c, Lower: lower.Sub(p.started).Nanoseconds(), Applied: at.Sub(p.started).Nanoseconds(), Upper: p.now().Sub(p.started).Nanoseconds()}
	g.history[c.EventID] = ack
	return ack, 200
}

func (p *Pool) serviceControl(w http.ResponseWriter, r *http.Request) {
	body, status := readBody(w, r)
	if status != 0 {
		http.Error(w, http.StatusText(status), status)
		return
	}
	var c ServiceCommand
	if contracts.DecodeStrict(body, &c) != nil {
		http.Error(w, "invalid command", 400)
		return
	}
	ack, status := p.applyService(c)
	if status != 200 {
		http.Error(w, http.StatusText(status), status)
		return
	}
	writeJSON(w, 200, ack)
}

func (ServiceAck) RequiredKeys() []string {
	return []string{"command", "lower_ns", "applied_ns", "upper_ns"}
}
