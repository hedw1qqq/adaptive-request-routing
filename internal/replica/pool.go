package replica

import (
	"container/list"
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"hash/fnv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

var (
	ErrQueueFull      = errors.New("replica: queue full")
	ErrUnavailable    = errors.New("replica: unavailable")
	ErrInjected       = errors.New("replica: injected upstream failure")
	ErrConflict       = errors.New("replica: event ID conflict")
	ErrInvalidRequest = errors.New("replica: invalid request")
	ErrEventLimit     = errors.New("replica: admin event history limit")
)

type Config struct {
	ID, RunID              string
	Workers, QueueCapacity int
	FaultSeed              uint64
	Workload               Workload
}
type Options struct {
	ResearchPause bool
	// Execute is an internal deterministic test seam; production leaves it nil.
	Execute func(context.Context, contracts.WorkRequest, float64) (string, error)
	// OnTerminal runs once per completed/valid rejected job outside state locks.
	// Its production adapter must enqueue without waiting for IO or queue space.
	OnTerminal func(Event)
}
type Result struct {
	Value                   string
	AdmitAt, StartAt, EndAt time.Time
	Multiplier              float64
}
type PoolSnapshot struct {
	Assigned, Executing, Queued int
	Ready, Closed               bool
	State                       contracts.AdminState
}
type job struct {
	ctx      context.Context
	request  contracts.WorkRequest
	queued   *list.Element
	done     chan struct{}
	result   Result
	err      error
	finished bool
}
type Pool struct {
	gate                 *serviceGate
	mu                   sync.Mutex
	config               Config
	started              time.Time
	bootID               string
	terminalCount        atomic.Uint64
	state                contracts.AdminState
	history              map[string]contracts.AdminResponse
	queue                *list.List
	ready                chan *job
	assigned, executing  int
	closed, stopSignaled bool
	workers              sync.WaitGroup
	workersDone          chan struct{}
	execute              func(context.Context, contracts.WorkRequest, float64) (string, error)
	onTerminal           func(Event)
	// now is an internal timing test seam; production always uses time.Now.
	now func() time.Time
}

func New(c Config, options Options) (*Pool, error) {
	if strings.TrimSpace(c.ID) == "" || len(c.ID) > 64 || strings.TrimSpace(c.RunID) == "" || len(c.RunID) > 64 || c.Workers < 1 || c.Workers > 1024 || c.QueueCapacity < 0 || c.QueueCapacity > 65536 {
		return nil, errors.New("invalid replica config")
	}
	if err := c.Workload.Validate(); err != nil {
		return nil, err
	}
	var bootBytes [16]byte
	if _, err := rand.Read(bootBytes[:]); err != nil {
		return nil, err
	}
	p := &Pool{config: c, started: time.Now(), bootID: hex.EncodeToString(bootBytes[:]), state: contracts.AdminState{RunID: c.RunID, EventID: "initial", ServiceMultiplier: 1, Available: true}, history: make(map[string]contracts.AdminResponse), queue: list.New(), ready: make(chan *job, c.Workers), workersDone: make(chan struct{})}
	if options.ResearchPause {
		if c.Workload.Profile != "delay" || options.Execute != nil {
			return nil, errors.New("research pause requires built-in delay workload")
		}
		p.gate = &serviceGate{changed: make(chan struct{}), history: make(map[string]ServiceAck)}
	}
	p.execute = options.Execute
	p.onTerminal = options.OnTerminal
	p.now = time.Now
	if p.execute == nil {
		p.execute = func(ctx context.Context, r contracts.WorkRequest, m float64) (string, error) {
			return c.Workload.Execute(ctx, r.WorkIndex, m)
		}
	}
	p.workers.Add(c.Workers)
	for i := 0; i < c.Workers; i++ {
		go p.worker()
	}
	go func() { p.workers.Wait(); close(p.workersDone) }()
	return p, nil
}

func (p *Pool) Do(ctx context.Context, request contracts.WorkRequest) (Result, error) {
	now := p.now()
	rejected := Result{AdmitAt: now, EndAt: now}
	if err := request.Validate(); err != nil {
		return rejected, ErrInvalidRequest
	}
	if request.RunID != p.config.RunID || request.WorkClass != p.config.Workload.Class(request.WorkIndex) {
		return rejected, ErrInvalidRequest
	}
	if err := ctx.Err(); err != nil {
		p.emit(request, rejected, err)
		return rejected, err
	}
	p.mu.Lock()
	// Admission is the point at which the bounded pool makes its decision.
	// Do not charge validation or mutex contention to the FIFO queue.
	admittedAt := p.now()
	rejected.AdmitAt, rejected.EndAt = admittedAt, admittedAt
	if p.closed || !p.state.Available {
		p.mu.Unlock()
		p.emit(request, rejected, ErrUnavailable)
		return rejected, ErrUnavailable
	}
	if p.failAtAdmission(request.WorkIndex) {
		p.mu.Unlock()
		p.emit(request, rejected, ErrInjected)
		return rejected, ErrInjected
	}
	j := &job{ctx: ctx, request: request, done: make(chan struct{}), result: Result{AdmitAt: admittedAt}}
	if p.assigned < p.config.Workers && !p.pausedLocked() {
		p.assigned++
		p.ready <- j // capacity invariant makes this nonblocking
	} else if p.queue.Len() < p.config.QueueCapacity {
		j.queued = p.queue.PushBack(j)
	} else {
		p.mu.Unlock()
		p.emit(request, rejected, ErrQueueFull)
		return rejected, ErrQueueFull
	}
	p.mu.Unlock()
	select {
	case <-j.done:
		return j.result, j.err
	case <-ctx.Done():
		p.mu.Lock()
		removed := false
		if !j.finished && j.queued != nil {
			p.queue.Remove(j.queued)
			j.queued = nil
			j.result.EndAt = p.now()
			j.err = ctx.Err()
			j.finished = true
			close(j.done)
			removed = true
		}
		result := j.result
		p.mu.Unlock()
		if removed {
			p.emit(request, result, ctx.Err())
		}
		return result, ctx.Err()
	}
}

// Called under p.mu. Fault draws do not depend on goroutine or arrival order.
func (p *Pool) failAtAdmission(index uint64) bool {
	hash := fnv.New64a()
	_, _ = hash.Write([]byte(p.state.EventID))
	return uniform(mix64(p.config.FaultSeed^mix64(index)^hash.Sum64())) < p.state.FailProbability
}

func (p *Pool) worker() {
	defer p.workers.Done()
	for j := range p.ready {
		p.mu.Lock()
		var value string
		var err error
		var finishedAt time.Time
		if p.gate != nil {
			value, err, finishedAt = p.runDelayLocked(j)
		} else {
			p.executing++
			j.result.StartAt = p.now()
			j.result.Multiplier = p.state.ServiceMultiplier
			multiplier := j.result.Multiplier
			p.mu.Unlock()
			value, err = p.execute(j.ctx, j.request, multiplier)
			// Capture service completion before waiting to reacquire the pool lock.
			// Otherwise unrelated admission/admin calls inflate service duration.
			finishedAt = p.now()
			p.mu.Lock()
		}
		j.result.Value = value
		j.result.EndAt = finishedAt
		j.err = err
		j.finished = true
		if !j.result.StartAt.IsZero() {
			p.executing--
		}
		p.assigned--
		close(j.done)
		p.dispatchLocked()
		p.stopLocked()
		p.mu.Unlock()
		p.emit(j.request, j.result, j.err)
	}
}

func (p *Pool) Apply(state contracts.AdminState) (contracts.AdminResponse, error) {
	if err := state.Validate(); err != nil {
		return contracts.AdminResponse{}, err
	}
	if state.RunID != p.config.RunID {
		return contracts.AdminResponse{}, ErrInvalidRequest
	}
	if err := p.config.Workload.CheckMultiplier(state.ServiceMultiplier); err != nil {
		return contracts.AdminResponse{}, err
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if previous, exists := p.history[state.EventID]; exists {
		if previous.State != state {
			return contracts.AdminResponse{}, ErrConflict
		}
		return previous, nil
	}
	if p.closed {
		return contracts.AdminResponse{}, ErrUnavailable
	}
	if len(p.history) >= 4096 {
		return contracts.AdminResponse{}, ErrEventLimit
	}
	now := p.now()
	response := contracts.AdminResponse{EventID: state.EventID, State: state, AppliedAtUTC: now.UTC().Format(time.RFC3339Nano), ReplicaOffsetNS: int64(now.Sub(p.started))}
	p.state = state
	p.history[state.EventID] = response
	return response, nil
}

func (p *Pool) Snapshot() PoolSnapshot {
	p.mu.Lock()
	defer p.mu.Unlock()
	return PoolSnapshot{Assigned: p.assigned, Executing: p.executing, Queued: p.queue.Len(), Ready: !p.closed && p.state.Available && p.state.FailProbability == 0, Closed: p.closed, State: p.state}
}
func (p *Pool) stopLocked() {
	if p.closed && p.assigned == 0 && p.queue.Len() == 0 && !p.stopSignaled {
		close(p.ready)
		p.stopSignaled = true
	}
}
func (p *Pool) Close(ctx context.Context) error {
	p.mu.Lock()
	if !p.closed {
		p.closed = true
		if p.pausedLocked() {
			close(p.gate.changed)
			p.dispatchLocked()
		}
	}
	p.stopLocked()
	p.mu.Unlock()
	select {
	case <-p.workersDone:
		return nil
	default:
	}
	select {
	case <-p.workersDone:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}
