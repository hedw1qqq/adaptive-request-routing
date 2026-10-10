// Package health serializes common active/passive health with public accounting.
package health

import (
	"context"
	"errors"
	"sync"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

var (
	ErrConfig       = errors.New("health: invalid configuration")
	ErrProbePending = errors.New("health: probe already pending")
	ErrProbeToken   = errors.New("health: foreign or consumed probe token")
	ErrRunStarted   = errors.New("health: scheduler already started")
)

type Config struct {
	Interval, Timeout, Cooldown time.Duration
	Failures, Successes         int
	Seed                        uint64
}

func DefaultConfig() Config {
	return Config{Interval: 200 * time.Millisecond, Timeout: 100 * time.Millisecond, Cooldown: 2 * time.Second, Failures: 3, Successes: 2, Seed: 1}
}

type realClock struct{}

func (realClock) Now() time.Time { return time.Now() }

type Transition struct {
	ID        routing.ReplicaID
	Available bool
	Epoch     uint64
	At        time.Time
}
type Options struct {
	Clock routing.Clock
	// Callback must enqueue without IO/waits; called outside all state locks.
	OnTransition func(Transition)
}
type State struct {
	ID                                                 routing.ReplicaID
	Available                                          bool
	Epoch                                              uint64
	ActiveFailures, PassiveFailures, RecoverySuccesses int
	DownSince                                          time.Time
	ProbePending                                       bool
}
type entry struct {
	state State
	probe *Probe
}
type Probe struct {
	owner *Manager
	id    routing.ReplicaID
	epoch uint64
}
type Manager struct {
	mu         sync.Mutex
	b          *routing.Balancer
	config     Config
	clock      routing.Clock
	lastNow    time.Time
	rows       []*entry
	byID       map[routing.ReplicaID]*entry
	closed     bool
	transition func(Transition)
	runStarted bool
	stopProbes context.CancelFunc
	runDone    chan struct{}
}

func New(c Config, b *routing.Balancer, options Options) (*Manager, error) {
	if b == nil || c.Interval <= 0 || c.Timeout <= 0 || c.Timeout >= c.Interval || c.Cooldown <= 0 || c.Failures < 1 || c.Successes < 1 {
		return nil, ErrConfig
	}
	clock := options.Clock
	if clock == nil {
		clock = realClock{}
	}
	now := clock.Now()
	if now.IsZero() {
		return nil, routing.ErrClock
	}
	s := b.Snapshot()
	if s.Closed || len(s.Replicas) == 0 {
		return nil, ErrConfig
	}
	m := &Manager{b: b, config: c, clock: clock, lastNow: now, byID: make(map[routing.ReplicaID]*entry, len(s.Replicas)), transition: options.OnTransition}
	for _, r := range s.Replicas {
		e := &entry{state: State{ID: r.ID, Available: r.Available, Epoch: r.Epoch}}
		if !r.Available {
			e.state.DownSince = now
		}
		m.rows = append(m.rows, e)
		m.byID[r.ID] = e
	}
	return m, nil
}
func (m *Manager) Pick() (*routing.Lease, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.closed {
		return nil, routing.ErrClosed
	}
	return m.b.Pick()
}
func (m *Manager) Snapshot() routing.Snapshot {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.b.Snapshot()
}
func (m *Manager) States() []State {
	m.mu.Lock()
	defer m.mu.Unlock()
	states := make([]State, len(m.rows))
	for i, e := range m.rows {
		states[i] = e.state
		states[i].ProbePending = e.probe != nil
	}
	return states
}
func (m *Manager) nowLocked() (time.Time, error) {
	now := m.clock.Now()
	if now.IsZero() || now.Before(m.lastNow) {
		return m.lastNow, routing.ErrClock
	}
	m.lastNow = now
	return now, nil
}
func (m *Manager) Complete(lease *routing.Lease, outcome routing.Outcome) (routing.Completion, error) {
	m.mu.Lock()
	// Always release first, including closed state, invalid clock or stale epochs.
	receipt, err := m.b.Complete(lease, outcome)
	var transition *Transition
	if err == nil && receipt.Eligible && !m.closed {
		e := m.byID[receipt.ReplicaID]
		if e != nil && e.state.Available && e.state.Epoch == receipt.CurrentEpoch {
			switch outcome.Kind {
			case routing.Success:
				e.state.PassiveFailures = 0
			case routing.TransportError, routing.Deadline, routing.UpstreamFailure, routing.InvalidResponse:
				e.state.PassiveFailures++
				if e.state.PassiveFailures >= m.config.Failures {
					var now time.Time
					now, err = m.nowLocked()
					if err == nil {
						transition, err = m.setLocked(e, false, now)
					}
				}
			}
		}
	}
	m.mu.Unlock()
	m.emit(transition)
	return receipt, err
}
func (m *Manager) setLocked(e *entry, available bool, now time.Time) (*Transition, error) {
	if e.state.Available == available {
		return nil, nil
	}
	if err := m.b.SetAvailable(e.state.ID, available); err != nil {
		return nil, err
	}
	e.state.Available = available
	e.state.Epoch++
	e.state.ActiveFailures = 0
	e.state.PassiveFailures = 0
	e.state.RecoverySuccesses = 0
	if available {
		e.state.DownSince = time.Time{}
	} else {
		e.state.DownSince = now
	}
	return &Transition{ID: e.state.ID, Available: available, Epoch: e.state.Epoch, At: now}, nil
}
func (m *Manager) emit(transition *Transition) {
	if transition != nil && m.transition != nil {
		m.transition(*transition)
	}
}
func (m *Manager) BeginProbe(id routing.ReplicaID) (*Probe, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.closed {
		return nil, routing.ErrClosed
	}
	e, ok := m.byID[id]
	if !ok {
		return nil, routing.ErrUnknownReplica
	}
	if e.probe != nil {
		return nil, ErrProbePending
	}
	p := &Probe{owner: m, id: id, epoch: e.state.Epoch}
	e.probe = p
	return p, nil
}
func (m *Manager) FinishProbe(p *Probe, success bool) error {
	m.mu.Lock()
	if p == nil || p.owner != m {
		m.mu.Unlock()
		return ErrProbeToken
	}
	e := m.byID[p.id]
	if e == nil || e.probe != p {
		m.mu.Unlock()
		return ErrProbeToken
	}
	e.probe = nil
	if m.closed || p.epoch != e.state.Epoch {
		m.mu.Unlock()
		return nil
	}
	now, err := m.nowLocked()
	if err != nil {
		m.mu.Unlock()
		return err
	}
	var transition *Transition
	if e.state.Available {
		if success {
			e.state.ActiveFailures = 0
		} else {
			e.state.ActiveFailures++
			if e.state.ActiveFailures >= m.config.Failures {
				transition, err = m.setLocked(e, false, now)
			}
		}
	} else if !success {
		e.state.RecoverySuccesses = 0
	} else if now.Sub(e.state.DownSince) >= m.config.Cooldown {
		e.state.RecoverySuccesses++
		if e.state.RecoverySuccesses >= m.config.Successes {
			transition, err = m.setLocked(e, true, now)
		}
	}
	m.mu.Unlock()
	m.emit(transition)
	return err
}
func (m *Manager) Close(ctx context.Context) error {
	m.mu.Lock()
	m.closed = true
	stop, done := m.stopProbes, m.runDone
	m.mu.Unlock()
	if stop != nil {
		stop()
	}
	err := m.b.Close(ctx)
	if done != nil {
		select {
		case <-done:
		case <-ctx.Done():
			err = errors.Join(err, ctx.Err())
		}
	}
	return err
}
