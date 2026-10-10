package replica

import (
	"context"
	"errors"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// Event describes the physical replica lifecycle; absent service stages are null.
type Event struct {
	SchemaVersion      int      `json:"schema_version"`
	ProtocolVersion    int      `json:"protocol_version"`
	RunID              string   `json:"run_id"`
	RequestID          string   `json:"request_id"`
	ReplicaID          string   `json:"replica_id"`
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
	if p.onTerminal == nil {
		return
	}
	event := Event{SchemaVersion: 1, ProtocolVersion: 2, RunID: request.RunID, RequestID: request.RequestID, ReplicaID: p.config.ID, AdmitOffsetNS: int64(result.AdmitAt.Sub(p.started)), EndOffsetNS: int64(result.EndAt.Sub(p.started)), WorkClass: request.WorkClass, Outcome: "success"}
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
