package replica

import (
	"context"
	"errors"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// Event describes the physical replica lifecycle; absent service stages are null.
type Event struct {
	SchemaVersion      int      `json:"schema_version"`
	ProtocolVersion    int      `json:"protocol_version"`
	RunID              string   `json:"run_id"`
	RequestID          string   `json:"request_id"`
	ReplicaID          string   `json:"replica_id"`
	BootID             string   `json:"boot_id"`
	TerminalSequence   uint64   `json:"terminal_sequence"`
	AdmitOffsetNS      int64    `json:"admit_offset_ns"`
	StartOffsetNS      *int64   `json:"start_offset_ns"`
	EndOffsetNS        int64    `json:"end_offset_ns"`
	QueueDurationNS    *int64   `json:"queue_duration_ns"`
	ServiceDurationNS  *int64   `json:"service_duration_ns"`
	CapturedMultiplier *float64 `json:"captured_multiplier"`
	WorkClass          string   `json:"work_class"`
	Outcome            string   `json:"outcome"`
}

func (p *Pool) emit(request contracts.WorkRequest, result Result, err error) {
	sequence := p.terminalCount.Add(1)
	if p.onTerminal == nil {
		return
	}
	event := Event{SchemaVersion: 1, ProtocolVersion: 2, RunID: request.RunID, RequestID: request.RequestID, ReplicaID: p.config.ID, AdmitOffsetNS: int64(result.AdmitAt.Sub(p.started)), EndOffsetNS: int64(result.EndAt.Sub(p.started)), WorkClass: request.WorkClass, Outcome: "success"}
	event.BootID, event.TerminalSequence = p.bootID, sequence
	if !result.StartAt.IsZero() {
		start := int64(result.StartAt.Sub(p.started))
		queue := int64(result.StartAt.Sub(result.AdmitAt))
		service := int64(result.EndAt.Sub(result.StartAt))
		multiplier := result.Multiplier
		event.StartOffsetNS = &start
		event.QueueDurationNS = &queue
		event.ServiceDurationNS = &service
		event.CapturedMultiplier = &multiplier
	}
	switch {
	case errors.Is(err, ErrQueueFull):
		event.Outcome = "queue_full"
	case errors.Is(err, ErrUnavailable):
		event.Outcome = "unavailable"
	case errors.Is(err, ErrInjected):
		event.Outcome = "upstream_5xx"
	case errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded):
		event.Outcome = "client_cancel"
	case err != nil:
		event.Outcome = "internal_error"
	}
	p.onTerminal(event)
}

// Lifecycle identifies a local monotonic domain. Its UTC origin is diagnostic,
// not a synchronized producer clock. A missing shutdown leaves tail loss unknown.
type Lifecycle struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	Kind            string `json:"kind"`
	Phase           string `json:"phase"`
	RunID           string `json:"run_id"`
	ReplicaID       string `json:"replica_id"`
	BootID          string `json:"boot_id"`
	OriginUTC       string `json:"origin_utc"`
	OffsetNS        int64  `json:"offset_ns"`
	TerminalCount   uint64 `json:"terminal_count"`
	Dropped         uint64 `json:"dropped"`
	WriteErrors     uint64 `json:"write_errors"`
}

func (Lifecycle) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "kind", "phase", "run_id", "replica_id", "boot_id", "origin_utc", "offset_ns", "terminal_count", "dropped", "write_errors"}
}

var bootPattern = regexp.MustCompile(`^[0-9a-f]{32}$`)
var bootUTC = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$`)

func (e Lifecycle) Validate() error {
	if e.SchemaVersion != 1 || e.ProtocolVersion != 2 || e.Kind != "replica_lifecycle" || e.Phase != "boot" && e.Phase != "shutdown" || !bootPattern.MatchString(e.BootID) || e.OffsetNS < 0 {
		return errors.New("invalid replica lifecycle")
	}
	for _, id := range []string{e.RunID, e.ReplicaID} {
		if !utf8.ValidString(id) || strings.TrimSpace(id) == "" || utf8.RuneCountInString(id) > 64 {
			return errors.New("invalid replica lifecycle identity")
		}
	}
	t, err := time.Parse(time.RFC3339Nano, e.OriginUTC)
	if err != nil || !bootUTC.MatchString(e.OriginUTC) || t.Year() < 1 {
		return errors.New("invalid replica origin")
	}
	_, offset := t.Zone()
	if offset != 0 {
		return errors.New("replica origin requires UTC")
	}
	if e.Phase == "boot" && (e.OffsetNS != 0 || e.TerminalCount != 0 || e.Dropped != 0 || e.WriteErrors != 0) {
		return errors.New("boot record must have initial counters")
	}
	return nil
}

func (p *Pool) Boot() Lifecycle {
	return Lifecycle{SchemaVersion: 1, ProtocolVersion: 2, Kind: "replica_lifecycle", Phase: "boot", RunID: p.config.RunID, ReplicaID: p.config.ID, BootID: p.bootID, OriginUTC: p.started.UTC().Format(time.RFC3339Nano)}
}

// ShutdownRecord must be emitted only after Pool.Close and the raw writer join.
// It reports counters; it does not itself certify a complete/valid experiment.
func (p *Pool) ShutdownRecord(dropped, writeErrors uint64) Lifecycle {
	e := p.Boot()
	e.Phase = "shutdown"
	e.OffsetNS = int64(p.now().Sub(p.started))
	e.TerminalCount = p.terminalCount.Load()
	e.Dropped = dropped
	e.WriteErrors = writeErrors
	return e
}
