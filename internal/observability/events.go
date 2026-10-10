package observability

import "github.com/hedw1qqq/adaptive-request-routing/routing"

type HealthEvent struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	EventType       string `json:"event_type"`
	RunID           string `json:"run_id"`
	ReplicaID       string `json:"replica_id"`
	Epoch           uint64 `json:"epoch"`
	Available       bool   `json:"available"`
	OffsetNS        int64  `json:"offset_ns"`
}

type RouterEvent struct {
	SchemaVersion      int      `json:"schema_version"`
	ProtocolVersion    int      `json:"protocol_version"`
	RunID              string   `json:"run_id"`
	RequestID          string   `json:"request_id"`
	ReserveOffsetNS    *int64   `json:"reserve_offset_ns"`
	TerminalOffsetNS   int64    `json:"terminal_offset_ns"`
	TokenID            *uint64  `json:"token_id"`
	ReplicaID          *string  `json:"replica_id"`
	Epoch              *uint64  `json:"epoch"`
	SelectedReason     string   `json:"selected_reason"`
	NBefore            *int     `json:"n_before"`
	ScoreSeconds       *float64 `json:"score_seconds"`
	DecisionWaitNS     *int64   `json:"decision_wait_ns"`
	DecisionComputeNS  *int64   `json:"decision_compute_ns"`
	FeedbackDurationNS *int64   `json:"feedback_duration_ns"`
	UpstreamDurationNS *int64   `json:"upstream_duration_ns"`
	Attempted          bool     `json:"attempted"`
	Outcome            string   `json:"outcome"`
	PenaltySampleNS    *int64   `json:"penalty_sample_ns"`
	EstimatorEligible  bool     `json:"estimator_eligible"`
	AgeActive          bool     `json:"age_active"`
	AgeChangesWinner   bool     `json:"age_changes_winner"`
}

type TraceCandidate struct {
	ReplicaID                string   `json:"replica_id"`
	NBefore                  int      `json:"n_before"`
	OldestAgeNS              int64    `json:"oldest_age_ns"`
	EWMASeconds              *float64 `json:"ewma_seconds"`
	FastSeconds              *float64 `json:"fast_seconds"`
	SlowSeconds              *float64 `json:"slow_seconds"`
	PeakSeconds              *float64 `json:"peak_seconds"`
	ScoreSeconds             float64  `json:"score_seconds"`
	HypotheticalScoreSeconds float64  `json:"hypothetical_score_seconds"`
}

type TraceEvent struct {
	SchemaVersion      int               `json:"schema_version"`
	ProtocolVersion    int               `json:"protocol_version"`
	RunID              string            `json:"run_id"`
	RequestID          string            `json:"request_id"`
	Candidates         [2]TraceCandidate `json:"candidates"`
	Winner             string            `json:"winner"`
	HypotheticalWinner string            `json:"hypothetical_winner"`
	SelectedReason     string            `json:"selected_reason"`
	ObservationSeed    uint64            `json:"observation_seed"`
}

func traceEvent(c RecorderConfig, requestID string, d routing.Decision) TraceEvent {
	t := TraceEvent{SchemaVersion: 1, ProtocolVersion: 2, RunID: c.RunID, RequestID: requestID, Winner: string(d.ReplicaID), HypotheticalWinner: string(d.HypotheticalWinner), SelectedReason: "policy", ObservationSeed: c.ObservationSeed}
	for i, s := range d.Candidates {
		row := TraceCandidate{ReplicaID: string(s.ReplicaID), NBefore: s.Inflight, OldestAgeNS: int64(s.OldestAge), ScoreSeconds: s.ScoreSeconds, HypotheticalScoreSeconds: s.HypotheticalScoreSeconds}
		switch d.PolicyID {
		case routing.P2CEWMA:
			row.EWMASeconds = ptr(s.EWMASeconds)
		case routing.P2CPeakEWMA:
			row.PeakSeconds = ptr(s.PeakSeconds)
		case routing.P2CDAE:
			row.FastSeconds = ptr(s.FastSeconds)
			row.SlowSeconds = ptr(s.SlowSeconds)
		}
		t.Candidates[i] = row
	}
	return t
}
