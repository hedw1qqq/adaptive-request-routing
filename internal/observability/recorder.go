// Package observability owns bounded diagnostics outside routing state locks.
package observability

import (
	"context"
	"errors"
	"io"
	"math"
	"strings"
	"sync/atomic"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/eventlog"
	"github.com/hedw1qqq/adaptive-request-routing/internal/health"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type RecorderConfig struct {
	RunID           string
	StartedAt       time.Time
	FeedbackPenalty time.Duration
	BufferCapacity  int
	ObservationSeed uint64
	TraceFraction   float64
}

type Recorder struct {
	config         RecorderConfig
	raw            *eventlog.Writer[RouterEvent]
	traces         *eventlog.Writer[TraceEvent]
	health         *eventlog.Writer[HealthEvent]
	recorded       atomic.Uint64
	invalid        atomic.Uint64
	ageActive      atomic.Uint64
	ageChanged     atomic.Uint64
	firstAgeChange atomic.Int64 // negative means none
}

func NewRecorder(c RecorderConfig, raw, traces io.Writer, healthOutput ...io.Writer) (*Recorder, error) {
	if len(healthOutput) > 1 {
		return nil, errors.New("multiple health output streams")
	}
	if strings.TrimSpace(c.RunID) == "" || utf8.RuneCountInString(c.RunID) > 64 || c.StartedAt.IsZero() || c.FeedbackPenalty <= 0 || c.BufferCapacity < 1 || c.BufferCapacity > 1048576 || math.IsNaN(c.TraceFraction) || math.IsInf(c.TraceFraction, 0) || c.TraceFraction < 0 || c.TraceFraction > 1 || (c.TraceFraction > 0 && traces == nil) {
		return nil, errors.New("invalid observation config")
	}
	w, err := eventlog.New[RouterEvent](raw, c.BufferCapacity)
	if err != nil {
		return nil, err
	}
	r := &Recorder{config: c, raw: w}
	r.firstAgeChange.Store(-1)
	if c.TraceFraction > 0 {
		r.traces, err = eventlog.New[TraceEvent](traces, c.BufferCapacity)
		if err != nil {
			_ = w.Close(context.Background()) // empty queue, no records submitted
			return nil, err
		}
	}
	if len(healthOutput) == 1 && healthOutput[0] != nil {
		r.health, err = eventlog.New[HealthEvent](healthOutput[0], c.BufferCapacity)
		if err != nil {
			return nil, errors.Join(err, r.Close(context.Background()))
		}
	}
	return r, nil
}

func ptr[T any](value T) *T { return &value }

func (r *Recorder) Record(e router.Terminal) {
	if e.RunID != r.config.RunID || e.RequestID == "" || e.TerminalAt.Before(r.config.StartedAt) {
		r.invalid.Add(1)
		return
	}
	row := RouterEvent{SchemaVersion: 1, ProtocolVersion: 2, RunID: e.RunID, RequestID: e.RequestID, TerminalOffsetNS: int64(e.TerminalAt.Sub(r.config.StartedAt)), SelectedReason: "reject", Attempted: e.Outcome.Attempted, Outcome: string(e.Outcome.Kind)}
	if e.Reserved {
		d := e.Decision
		if d.At.Before(r.config.StartedAt) || e.TerminalAt.Before(d.At) {
			r.invalid.Add(1)
			return
		}
		row.ReserveOffsetNS, row.TokenID, row.ReplicaID, row.Epoch = ptr(int64(d.At.Sub(r.config.StartedAt))), ptr(d.Sequence), ptr(string(d.ReplicaID)), ptr(d.Epoch)
		row.SelectedReason, row.NBefore = string(d.Reason), ptr(d.InflightBefore)
		row.DecisionWaitNS, row.DecisionComputeNS = ptr(int64(d.WaitDuration)), ptr(int64(d.ComputeDuration))
		if d.ScoreKnown {
			row.ScoreSeconds = ptr(d.ScoreSeconds)
		}
		row.FeedbackDurationNS, row.EstimatorEligible = ptr(int64(e.Completion.FeedbackDuration)), e.Completion.Eligible
		row.AgeActive, row.AgeChangesWinner = d.AgeActive, d.AgeChangesWinner
		if d.AgeActive {
			r.ageActive.Add(1)
		}
		if d.AgeChangesWinner {
			r.ageChanged.Add(1)
			value := int64(d.At.Sub(r.config.StartedAt))
			for {
				old := r.firstAgeChange.Load()
				if old >= 0 && old <= value {
					break
				}
				if r.firstAgeChange.CompareAndSwap(old, value) {
					break
				}
			}
		}
		if e.Completion.Eligible && e.Outcome.Kind != routing.Success {
			row.PenaltySampleNS = ptr(int64(r.config.FeedbackPenalty))
		}
		if d.CandidateCount == 2 && d.Reason == routing.PolicySelection && r.traces != nil && sampleTrace(r.config.ObservationSeed, d.Sequence, r.config.TraceFraction) {
			r.traces.Submit(traceEvent(r.config, e.RequestID, d))
		}
	}
	if e.Outcome.Attempted {
		row.UpstreamDurationNS = ptr(int64(e.UpstreamDuration))
	}
	if e.CompleteError != nil || row.Outcome == "internal_error" {
		r.invalid.Add(1)
		row.Outcome, row.EstimatorEligible, row.PenaltySampleNS = "internal_error", false, nil
	}
	r.recorded.Add(1)
	r.raw.Submit(row)
}

// Stateless SplitMix64 sampling is independent of policy RNG and scheduling.
func sampleTrace(seed, sequence uint64, fraction float64) bool {
	x := seed ^ sequence
	x += 0x9e3779b97f4a7c15
	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9
	x = (x ^ (x >> 27)) * 0x94d049bb133111eb
	x ^= x >> 31
	return float64(x>>11)*(1.0/(1<<53)) < fraction
}

func (r *Recorder) Recorded() uint64 { return r.recorded.Load() }
func (r *Recorder) RecordHealth(e health.Transition) {
	if r.health == nil {
		return
	}
	if e.At.Before(r.config.StartedAt) {
		r.invalid.Add(1)
		return
	}
	r.health.Submit(HealthEvent{SchemaVersion: 1, ProtocolVersion: 2, EventType: "health_transition", RunID: r.config.RunID, ReplicaID: string(e.ID), Epoch: e.Epoch, Available: e.Available, OffsetNS: int64(e.At.Sub(r.config.StartedAt))})
}
func (r *Recorder) Invalid() uint64          { return r.invalid.Load() }
func (r *Recorder) AgeActive() uint64        { return r.ageActive.Load() }
func (r *Recorder) AgeChangesWinner() uint64 { return r.ageChanged.Load() }
func (r *Recorder) FirstAgeChange() (time.Duration, bool) {
	n := r.firstAgeChange.Load()
	return time.Duration(n), n >= 0
}
func (r *Recorder) Dropped() uint64 {
	n := r.raw.Dropped()
	if r.traces != nil {
		n += r.traces.Dropped()
	}
	if r.health != nil {
		n += r.health.Dropped()
	}
	return n
}
func (r *Recorder) WriteErrors() uint64 {
	n := r.raw.WriteErrors()
	if r.traces != nil {
		n += r.traces.WriteErrors()
	}
	if r.health != nil {
		n += r.health.WriteErrors()
	}
	return n
}
func (r *Recorder) Close(ctx context.Context) error {
	err := r.raw.Close(ctx)
	if r.traces != nil {
		err = errors.Join(err, r.traces.Close(ctx))
	}
	if r.health != nil {
		err = errors.Join(err, r.health.Close(ctx))
	}
	if r.Invalid() > 0 {
		err = errors.Join(err, errors.New("invalid router observations"))
	}
	return err
}
