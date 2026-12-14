package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const maxControlCommands = 4096
const maxControlResponse = 8 << 10

type AdminTarget struct {
	ID     string `json:"id"`
	Origin string `json:"origin"`
}

// ProcessControl implementations must verify owned process state before
// returning success. Start does not certify readiness or router health recovery.
type ProcessControl interface {
	Stop(context.Context, string) error
	Start(context.Context, string) error
}
type ControlOptions struct {
	Timeout time.Duration
	// ProcessTimeout bounds the entire verified stop/start, including pre/post
	// ownership checks. Zero retains Timeout; individual Docker calls stay bounded.
	ProcessTimeout time.Duration
	// Record is called serially with independently owned records. Nil returns
	// records to the caller without writing a timeline file.
	Record    func(TimelineEvent) error
	Processes ProcessControl
	// RecordBinding persists an independent copy before measurement dispatch.
	// Nil leaves artifact persistence to the caller; neither case seals a run.
	RecordBinding          func(ProducerBinding) error
	RecordMonotonicBinding func(MonotonicProducerBinding) error
}
type Controller struct {
	studyBoot                                 string
	mu                                        sync.Mutex
	runID                                     string
	origins                                   map[string]string
	client                                    *http.Client
	transport                                 *http.Transport
	options                                   ControlOptions
	config                                    Config
	initialized, ready, eventsStarted, closed bool
	lifetime                                  context.Context
	cancel                                    context.CancelFunc
	// Private test seams; production retains Go monotonic time.
	now       func() time.Time
	waitUntil func(context.Context, time.Time) error
}

func validControlID(id string) bool {
	return utf8.ValidString(id) && strings.TrimSpace(id) != "" && utf8.RuneCountInString(id) <= 64
}
func controlOrigin(origin string) (string, error) {
	u, err := url.Parse(origin)
	if err != nil || len(origin) > 2048 || u.Scheme != "http" || u.Hostname() == "" || u.User != nil || u.Opaque != "" || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || u.RawPath != "" || (u.Path != "" && u.Path != "/") {
		return "", errors.New("admin endpoint must be an HTTP origin without credentials")
	}
	port := 80
	if u.Port() != "" {
		port, err = strconv.Atoi(u.Port())
		if err != nil || port < 1 || port > 65535 {
			return "", errors.New("invalid admin port")
		}
	}
	return "http://" + net.JoinHostPort(strings.ToLower(u.Hostname()), strconv.Itoa(port)), nil
}

func NewController(runID string, targets []AdminTarget, options ControlOptions) (*Controller, error) {
	if !validControlID(runID) || len(targets) < 1 || len(targets) > 128 || options.Timeout <= 0 || options.Timeout > 5*time.Second || options.ProcessTimeout < 0 || options.ProcessTimeout > 60*time.Second || options.ProcessTimeout > 0 && options.Processes == nil {
		return nil, errors.New("invalid control identity, targets or timeouts")
	}
	if options.ProcessTimeout == 0 {
		options.ProcessTimeout = options.Timeout
	}
	origins := make(map[string]string, len(targets))
	seen := make(map[string]bool, len(targets))
	for _, target := range targets {
		origin, err := controlOrigin(target.Origin)
		if err != nil {
			return nil, err
		}
		if !validControlID(target.ID) || origins[target.ID] != "" || seen[origin] {
			return nil, errors.New("duplicate or invalid admin target")
		}
		origins[target.ID] = origin
		seen[origin] = true
	}
	// Fresh connections and nil GetBody prevent transparent transport replay.
	// No environment proxy, redirects, cookie jar, or application retry.
	transport := &http.Transport{Proxy: nil, DialContext: (&net.Dialer{Timeout: options.Timeout}).DialContext, DisableKeepAlives: true, ResponseHeaderTimeout: options.Timeout, MaxResponseHeaderBytes: maxControlResponse}
	lifetime, cancel := context.WithCancel(context.Background())
	c := &Controller{runID: runID, origins: origins, transport: transport, options: options, lifetime: lifetime, cancel: cancel, now: time.Now}
	c.client = &http.Client{Transport: transport, Timeout: options.Timeout, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	c.waitUntil = func(ctx context.Context, deadline time.Time) error {
		if err := ctx.Err(); err != nil {
			return err
		}
		delay := time.Until(deadline)
		if delay <= 0 {
			return nil
		}
		timer := time.NewTimer(delay)
		defer timer.Stop()
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-timer.C:
			return ctx.Err()
		}
	}
	return c, nil
}

// Close cancels pending waits/IO and prevents future batches. The owner must join
// its active Initialize/RunEvents call before disposing the recorder/processes.
func (c *Controller) Close() {
	c.mu.Lock()
	c.closed = true
	c.cancel()
	c.mu.Unlock()
	c.transport.CloseIdleConnections()
}

func (c *Controller) operationContext(parent context.Context) (context.Context, func()) {
	ctx, cancel := context.WithCancel(parent)
	stop := context.AfterFunc(c.lifetime, cancel)
	if c.lifetime.Err() != nil {
		cancel()
	}
	return ctx, func() { stop(); cancel() }
}

// Initialize snapshots and validates the entire configuration before sending
// anything. One controller is used for one fresh run, never for replay/retry.
func (c *Controller) Initialize(ctx context.Context, cfg Config) ([]TimelineEvent, error) {
	data, err := json.Marshal(cfg)
	if err != nil {
		return nil, err
	}
	cfg, err = DecodeConfig(data, ".json")
	if err != nil {
		return nil, err
	}
	if len(cfg.Replicas.Endpoints) != len(c.origins) {
		return nil, errors.New("admin target count mismatch")
	}
	keys := make(map[string]bool)
	count := len(cfg.InitialStates)
	for i, s := range cfg.InitialStates {
		if c.origins[s.ReplicaID] == "" {
			return nil, errors.New("missing admin target")
		}
		keys[s.ReplicaID+"\x00"+fmt.Sprintf("init-state-%d", i)] = true
	}
	for _, e := range cfg.Events {
		if e.Type != "state" && c.options.Processes == nil {
			return nil, errors.New("process control adapter required")
		}
		count += len(e.ReplicaIDs)
		for _, target := range e.ReplicaIDs {
			key := target + "\x00" + e.EventID
			if keys[key] {
				return nil, errors.New("duplicate control target/event")
			}
			keys[key] = true
		}
	}
	if count > maxControlCommands {
		return nil, errors.New("control command ledger exceeds 4096")
	}
	c.mu.Lock()
	if c.closed || c.initialized {
		c.mu.Unlock()
		return nil, errors.New("controller closed or already initialized")
	}
	c.initialized = true
	c.config = cfg
	c.mu.Unlock()
	ctx, cleanup := c.operationContext(ctx)
	defer cleanup()
	anchor := TimeAnchor{Origin: c.now()}
	commands := make([]controlCommand, len(cfg.InitialStates))
	for i, s := range cfg.InitialStates {
		commands[i] = controlCommand{eventID: fmt.Sprintf("init-state-%d", i), target: s.ReplicaID, action: "state", state: copyPointer(&s.State)}
	}
	records := c.batch(ctx, commands, "initialization", anchor)
	err = c.record(records)
	c.mu.Lock()
	c.ready = err == nil && !c.closed
	c.mu.Unlock()
	return records, err
}

// RunEvents schedules the immutable initialized timeline relative to the actual
// producer phase anchor. It cannot establish that anchor's measurement accuracy.
func (c *Controller) RunEvents(ctx context.Context, anchor TimeAnchor) ([]TimelineEvent, error) {
	if anchor.Origin.IsZero() || anchor.Origin == anchor.Origin.Round(0) || anchor.Uncertainty != nil && *anchor.Uncertainty < 0 || c.now().Before(anchor.Origin) {
		return nil, errors.New("measurement anchor requires host monotonic time, nonnegative uncertainty and past origin")
	}
	anchor.Uncertainty = copyPointer(anchor.Uncertainty)
	cfg, err := c.claimEvents()
	if err != nil {
		return nil, err
	}
	return c.executeEvents(ctx, cfg, anchor, false)
}

func (c *Controller) claimEvents() (Config, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.closed || !c.ready || c.eventsStarted {
		return Config{}, errors.New("controller not ready or events already started")
	}
	c.eventsStarted = true
	return c.config, nil
}

func (c *Controller) executeEvents(ctx context.Context, cfg Config, anchor TimeAnchor, waitForOrigin bool) ([]TimelineEvent, error) {
	ctx, cleanup := c.operationContext(ctx)
	defer cleanup()
	var records []TimelineEvent
	var barrierErr error
	if waitForOrigin {
		barrierErr = c.waitUntil(ctx, anchor.Origin)
	}
	result := barrierErr
	for _, e := range cfg.Events {
		offset := time.Duration(e.OffsetS * float64(time.Second))
		waitErr := barrierErr
		if waitErr == nil {
			waitErr = c.waitUntil(ctx, anchor.Origin.Add(offset))
		}
		commands := make([]controlCommand, len(e.ReplicaIDs))
		for i, target := range e.ReplicaIDs {
			commands[i] = controlCommand{eventID: e.EventID, target: target, action: e.Type, state: copyPointer(e.State), offset: int64(offset)}
		}
		var batch []TimelineEvent
		if waitErr != nil {
			for _, command := range commands {
				row := c.row(command, "measurement", anchor)
				setFailure(&row, contextReason(waitErr))
				batch = append(batch, row)
			}
			result = errors.Join(result, waitErr)
		} else {
			batch = c.batch(ctx, commands, "measurement", anchor)
		}
		result = errors.Join(result, c.record(batch))
		records = append(records, batch...)
	}
	return records, result
}

type controlCommand struct {
	eventID, target, action string
	state                   *FaultState
	offset                  int64
}

func (c *Controller) row(cmd controlCommand, phase string, anchor TimeAnchor) TimelineEvent {
	e := TimelineEvent{SchemaVersion: 1, ProtocolVersion: 2, RunID: c.runID, EventID: cmd.eventID, Target: cmd.target, Phase: phase, Action: cmd.action, OriginUTC: anchor.Origin.UTC().Format(time.RFC3339Nano), PlannedOffsetNS: cmd.offset, State: copyPointer(cmd.state), Outcome: "failed"}
	if anchor.Uncertainty != nil {
		n := int64(*anchor.Uncertainty)
		e.AnchorUncertaintyNS = &n
	}
	return e
}
func (c *Controller) batch(ctx context.Context, commands []controlCommand, phase string, anchor TimeAnchor) []TimelineEvent {
	rows := make([]TimelineEvent, len(commands))
	var wg sync.WaitGroup
	for i, cmd := range commands {
		wg.Add(1)
		go func() { defer wg.Done(); rows[i] = c.execute(ctx, cmd, phase, anchor) }()
	}
	wg.Wait()
	return rows
}
func setFailure(e *TimelineEvent, reason string) { e.Outcome = "failed"; e.FailureReason = &reason }
func contextReason(err error) string {
	if errors.Is(err, context.DeadlineExceeded) {
		return "deadline"
	}
	return "canceled"
}
func adminState(runID, eventID string, s FaultState) contracts.AdminState {
	return contracts.AdminState{RunID: runID, EventID: eventID, ServiceMultiplier: s.ServiceMultiplier, Available: s.Available, FailProbability: s.FailProbability}
}

func (c *Controller) execute(ctx context.Context, cmd controlCommand, phase string, anchor TimeAnchor) TimelineEvent {
	e := c.row(cmd, phase, anchor)
	if err := ctx.Err(); err != nil {
		setFailure(&e, contextReason(err))
		return e
	}
	var req *http.Request
	if cmd.action == "state" {
		body, _ := json.Marshal(adminState(c.runID, cmd.eventID, *cmd.state))
		req, _ = http.NewRequestWithContext(ctx, http.MethodPut, c.origins[cmd.target]+"/admin/v1/state", bytes.NewReader(body))
		req.GetBody = nil
		req.Header.Set("Content-Type", "application/json")
	}
	sent := c.now()
	lower := int64(sent.Sub(anchor.Origin))
	if lower < 0 {
		setFailure(&e, "clock_error")
		return e
	}
	e.Attempted = true
	sentUTC := sent.UTC().Format(time.RFC3339Nano)
	e.SentUTC = &sentUTC
	var ack time.Time
	if cmd.action == "state" {
		response, err := c.client.Do(req)
		if err != nil {
			reason := "request_failed"
			if ctx.Err() != nil {
				reason = contextReason(ctx.Err())
			} else if errors.Is(err, context.DeadlineExceeded) {
				reason = "deadline"
			}
			setFailure(&e, reason)
			return e
		}
		defer response.Body.Close()
		body, err := io.ReadAll(io.LimitReader(response.Body, maxControlResponse+1))
		if err != nil || len(body) > maxControlResponse {
			setFailure(&e, "invalid_ack")
			return e
		}
		ack = c.now()
		ackUTC := ack.UTC().Format(time.RFC3339Nano)
		e.AckUTC = &ackUTC
		if response.StatusCode != http.StatusOK {
			setFailure(&e, "unexpected_status")
			return e
		}
		media, _, mimeErr := mime.ParseMediaType(response.Header.Get("Content-Type"))
		value, parseErr := strictJSON(body)
		var reply contracts.AdminResponse
		if mimeErr != nil || media != "application/json" || !utf8.Valid(body) || parseErr != nil || schemas.Validate("admin-response", value) != nil || contracts.DecodeStrict(body, &reply) != nil || reply.EventID != cmd.eventID || reply.State != adminState(c.runID, cmd.eventID, *cmd.state) || !validUTC(reply.AppliedAtUTC) {
			setFailure(&e, "invalid_ack")
			return e
		}
		e.ReportedAppliedUTC = &reply.AppliedAtUTC
		e.ReportedReplicaOffsetNS = &reply.ReplicaOffsetNS
	} else {
		callCtx, cancel := context.WithTimeout(ctx, c.options.ProcessTimeout)
		var err error
		if cmd.action == "stop" {
			err = c.options.Processes.Stop(callCtx, cmd.target)
		} else {
			err = c.options.Processes.Start(callCtx, cmd.target)
		}
		if contextErr := callCtx.Err(); contextErr != nil {
			err = errors.Join(err, contextErr)
		}
		cancel()
		if err != nil {
			reason := "process_failed"
			if ctx.Err() != nil {
				reason = contextReason(ctx.Err())
			} else if errors.Is(err, context.DeadlineExceeded) {
				reason = "deadline"
			}
			setFailure(&e, reason)
			return e
		}
		ack = c.now()
		ackUTC := ack.UTC().Format(time.RFC3339Nano)
		e.AckUTC = &ackUTC
	}
	upper := int64(ack.Sub(anchor.Origin))
	if upper < lower {
		e.ReportedAppliedUTC = nil
		e.ReportedReplicaOffsetNS = nil
		setFailure(&e, "clock_error")
		return e
	}
	e.Outcome = "applied"
	e.ActualLowerOffsetNS = &lower
	e.ActualUpperOffsetNS = &upper
	return e
}

func (c *Controller) record(records []TimelineEvent) error {
	var result error
	for _, e := range records {
		if err := e.Validate(); err != nil {
			result = errors.Join(result, err)
		}
		if e.Outcome != "applied" {
			result = errors.Join(result, fmt.Errorf("control %s/%s failed: %s", e.Target, e.EventID, *e.FailureReason))
			if *e.FailureReason == "canceled" {
				result = errors.Join(result, context.Canceled)
			}
			if *e.FailureReason == "deadline" {
				result = errors.Join(result, context.DeadlineExceeded)
			}
		}
		if c.options.Record != nil {
			if err := c.options.Record(cloneTimeline(e)); err != nil {
				result = errors.Join(result, err)
			}
		}
	}
	return result
}
