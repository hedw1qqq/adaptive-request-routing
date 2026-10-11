package experiment

import (
	"context"
	"errors"
	"time"
)

// RunProducerEvents binds owned source probes, records the result, waits the
// monotonic measurement boundary, then schedules the initialized event batch.
// It does not launch the producer or certify clock accuracy/scientific validity.
// Bad source or recorder failure invalidates this one-shot batch; never replay.
func (c *Controller) RunProducerEvents(ctx context.Context, clock *ProducerClock, source ProducerAnchor, receipt time.Time, warmup time.Duration) (ProducerBinding, []TimelineEvent, error) {
	if clock == nil || clock.runID != c.runID {
		return ProducerBinding{}, nil, ErrProducerClock
	}
	cfg, err := c.claimEvents()
	if err != nil {
		return ProducerBinding{}, nil, err
	}
	binding, err := clock.Bind(source, receipt, warmup)
	if err != nil {
		return ProducerBinding{}, nil, err
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	var recordErr error
	if c.options.RecordBinding != nil {
		recordErr = c.options.RecordBinding(cloneProducerBinding(binding))
		if recordErr != nil {
			// Planned commands are not attempted after the owner's persistence
			// failure. Return the original error alongside canceled timeline rows.
			cancel()
		}
	}
	rows, runErr := c.executeEvents(ctx, cfg, binding.Anchor, true)
	return binding, rows, errors.Join(recordErr, runErr)
}

func cloneProducerBinding(b ProducerBinding) ProducerBinding {
	b.Producer.ClockProbes = append([]ProducerProbe(nil), b.Producer.ClockProbes...)
	b.HostProbes = append([]HostClockProbe(nil), b.HostProbes...)
	b.ClockErrorBoundNS = copyPointer(b.ClockErrorBoundNS)
	b.Anchor.Uncertainty = copyPointer(b.Anchor.Uncertainty)
	return b
}
