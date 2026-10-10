package experiment

import (
	"errors"
	"regexp"
	"time"
)

// TimeAnchor binds host monotonic elapsed time to a phase origin. A nil
// uncertainty explicitly means that producer/host clock binding is unverified.
type TimeAnchor struct {
	Origin      time.Time
	Uncertainty *time.Duration
}

// TimelineEvent describes observed control execution, not a planned application
// time. Failed ACKs cannot establish whether a remote command took effect.
type TimelineEvent struct {
	SchemaVersion           int         `json:"schema_version"`
	ProtocolVersion         int         `json:"protocol_version"`
	RunID                   string      `json:"run_id"`
	EventID                 string      `json:"event_id"`
	Target                  string      `json:"target"`
	Phase                   string      `json:"phase"`
	Action                  string      `json:"action"`
	OriginUTC               string      `json:"origin_utc"`
	PlannedOffsetNS         int64       `json:"planned_offset_ns"`
	Attempted               bool        `json:"attempted"`
	SentUTC                 *string     `json:"sent_utc"`
	AckUTC                  *string     `json:"ack_utc"`
	State                   *FaultState `json:"state"`
	Outcome                 string      `json:"outcome"`
	ActualLowerOffsetNS     *int64      `json:"actual_lower_offset_ns"`
	ActualUpperOffsetNS     *int64      `json:"actual_upper_offset_ns"`
	AnchorUncertaintyNS     *int64      `json:"anchor_uncertainty_ns"`
	ReportedAppliedUTC      *string     `json:"reported_applied_utc"`
	ReportedReplicaOffsetNS *int64      `json:"reported_replica_offset_ns"`
	FailureReason           *string     `json:"failure_reason"`
}

var timelineUTC = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$`)

func validUTC(value string) bool {
	if !timelineUTC.MatchString(value) {
		return false
	}
	t, err := time.Parse(time.RFC3339Nano, value)
	if err != nil || t.Year() < 1 {
		return false
	}
	_, offset := t.Zone()
	return offset == 0
}

// Validate enforces relational invariants in addition to the JSON schema. UTC
// ordering is deliberately not used: the host wall clock can step during a run.
func (e TimelineEvent) Validate() error {
	if e.SchemaVersion != 1 || e.ProtocolVersion != 2 || !validControlID(e.RunID) || !validControlID(e.EventID) || !validControlID(e.Target) || !validUTC(e.OriginUTC) || e.PlannedOffsetNS < 0 {
		return errors.New("invalid timeline identity or origin")
	}
	if e.Phase != "initialization" && e.Phase != "measurement" || e.Action != "state" && e.Action != "stop" && e.Action != "start" || e.Phase == "initialization" && (e.Action != "state" || e.PlannedOffsetNS != 0) {
		return errors.New("invalid timeline phase/action")
	}
	if (e.Action == "state") != (e.State != nil) {
		return errors.New("timeline state/action mismatch")
	}
	if e.State != nil {
		s := adminState(e.RunID, e.EventID, *e.State)
		if err := s.Validate(); err != nil {
			return err
		}
	}
	if e.Attempted != (e.SentUTC != nil) || !e.Attempted && e.AckUTC != nil {
		return errors.New("timeline attempt/timestamps mismatch")
	}
	for _, s := range []*string{e.SentUTC, e.AckUTC, e.ReportedAppliedUTC} {
		if s != nil && !validUTC(*s) {
			return errors.New("invalid timeline UTC")
		}
	}
	if e.AnchorUncertaintyNS != nil && *e.AnchorUncertaintyNS < 0 || e.ReportedReplicaOffsetNS != nil && *e.ReportedReplicaOffsetNS < 0 {
		return errors.New("negative timeline uncertainty or boot offset")
	}
	if (e.ReportedAppliedUTC == nil) != (e.ReportedReplicaOffsetNS == nil) || e.Action != "state" && e.ReportedAppliedUTC != nil {
		return errors.New("invalid replica reporting fields")
	}
	switch e.Outcome {
	case "applied":
		if !e.Attempted || e.AckUTC == nil || e.ActualLowerOffsetNS == nil || e.ActualUpperOffsetNS == nil || *e.ActualLowerOffsetNS < 0 || *e.ActualUpperOffsetNS < *e.ActualLowerOffsetNS || e.FailureReason != nil || e.Action == "state" && e.ReportedAppliedUTC == nil {
			return errors.New("application requires validated ACK and ordered bounds")
		}
	case "failed":
		if e.ActualLowerOffsetNS != nil || e.ActualUpperOffsetNS != nil || e.FailureReason == nil || !validFailureReason(*e.FailureReason) || e.ReportedAppliedUTC != nil {
			return errors.New("failed command cannot claim application")
		}
	default:
		return errors.New("invalid timeline outcome")
	}
	return nil
}

func validFailureReason(reason string) bool {
	switch reason {
	case "canceled", "deadline", "request_failed", "unexpected_status", "invalid_ack", "process_failed", "clock_error":
		return true
	}
	return false
}

func copyPointer[T any](p *T) *T {
	if p == nil {
		return nil
	}
	v := *p
	return &v
}
func cloneTimeline(e TimelineEvent) TimelineEvent {
	e.SentUTC = copyPointer(e.SentUTC)
	e.AckUTC = copyPointer(e.AckUTC)
	e.State = copyPointer(e.State)
	e.ActualLowerOffsetNS = copyPointer(e.ActualLowerOffsetNS)
	e.ActualUpperOffsetNS = copyPointer(e.ActualUpperOffsetNS)
	e.AnchorUncertaintyNS = copyPointer(e.AnchorUncertaintyNS)
	e.ReportedAppliedUTC = copyPointer(e.ReportedAppliedUTC)
	e.ReportedReplicaOffsetNS = copyPointer(e.ReportedReplicaOffsetNS)
	e.FailureReason = copyPointer(e.FailureReason)
	return e
}
