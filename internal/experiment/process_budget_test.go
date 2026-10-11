package experiment

import (
	"context"
	"errors"
	"sync/atomic"
	"testing"
	"time"
)

type deadlineProcess struct{ requireLong bool }

func (p deadlineProcess) Stop(ctx context.Context, _ string) error {
	deadline, ok := ctx.Deadline()
	if !ok || p.requireLong && time.Until(deadline) < 500*time.Millisecond {
		return context.DeadlineExceeded
	}
	if !p.requireLong {
		<-ctx.Done()
		return ctx.Err()
	}
	return nil
}
func (p deadlineProcess) Start(ctx context.Context, id string) error { return p.Stop(ctx, id) }

func TestProcessAggregateBudgetAndParentCancellation(t *testing.T) {
	var calls atomic.Int64
	cfg := controlConfig(t)
	cfg.Events = []ConfigEvent{{OffsetS: 0, EventID: "owned-stop", Type: "stop", ReplicaIDs: []string{"replica-1"}}}
	for _, aggregate := range []time.Duration{0, time.Second} {
		c, err := NewController("test-control", controlTargets(t, echoAdmin), ControlOptions{Timeout: 100 * time.Millisecond, Processes: deadlineProcess{requireLong: true}, ProcessTimeout: aggregate})
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(c.Close)
		if _, err := c.Initialize(context.Background(), cfg); err != nil {
			t.Fatal(err)
		}
		rows, err := c.RunEvents(context.Background(), TimeAnchor{Origin: time.Now()})
		if len(rows) != 1 {
			t.Fatal(rows, err)
		}
		if aggregate == 0 {
			if !errors.Is(err, context.DeadlineExceeded) || rows[0].Outcome != "failed" {
				t.Fatal("default process budget changed", rows, err)
			}
		} else if err != nil || rows[0].Outcome != "applied" {
			t.Fatal("HTTP budget truncated composite process control", rows, err)
		}
		assertTimeline(t, rows[0])
	}
	for _, aggregate := range []time.Duration{0, time.Second} {
		c := phaseController(t, ControlOptions{Processes: deadlineProcess{}, ProcessTimeout: aggregate}, &calls)
		if _, err := c.Initialize(context.Background(), cfg); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		rows, err := c.RunEvents(ctx, TimeAnchor{Origin: time.Now()})
		if !errors.Is(err, context.Canceled) || len(rows) != 1 || rows[0].Attempted {
			t.Fatal("aggregate budget bypassed parent cancellation", rows, err)
		}
	}
}

func TestProcessBudgetConfigurationRejection(t *testing.T) {
	targets := controlTargets(t, echoAdmin)
	for _, options := range []ControlOptions{
		{Timeout: time.Second, ProcessTimeout: -time.Nanosecond, Processes: deadlineProcess{}},
		{Timeout: time.Second, ProcessTimeout: 61 * time.Second, Processes: deadlineProcess{}},
		{Timeout: time.Second, ProcessTimeout: time.Second},
	} {
		if c, err := NewController("test-control", targets, options); err == nil {
			c.Close()
			t.Fatal("invalid process budget accepted", options)
		}
	}
}
