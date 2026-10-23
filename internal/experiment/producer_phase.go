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
	rows, err := c.runBoundProducerEvents(ctx, cfg, binding.Anchor, func() error {
		if c.options.RecordBinding != nil {
			return c.options.RecordBinding(cloneProducerBinding(binding))
		}
		return nil
	})
	return binding, rows, err
}

func (c *Controller) RunMonotonicProducerEvents(ctx context.Context, clock *ProducerClock, source MonotonicProducerAnchor, receipt time.Time, warmup time.Duration) (MonotonicProducerBinding, []TimelineEvent, error) {
	if clock == nil || clock.runID != c.runID {
		return MonotonicProducerBinding{}, nil, ErrProducerClock
	}
	cfg, err := c.claimEvents()
	if err != nil {
		return MonotonicProducerBinding{}, nil, err
	}
	binding, err := clock.BindMonotonic(source, receipt, warmup)
	if err != nil {
		return MonotonicProducerBinding{}, nil, err
	}
	rows, err := c.runBoundProducerEvents(ctx, cfg, binding.Anchor, func() error {
		if c.options.RecordMonotonicBinding != nil {
			return c.options.RecordMonotonicBinding(cloneMonotonicProducerBinding(binding))
		}
		return nil
	})
	return binding, rows, err
}

func (c *Controller) runBoundProducerEvents(ctx context.Context, cfg Config, anchor TimeAnchor, record func() error) ([]TimelineEvent, error) {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	recordErr := record()
	if recordErr != nil {
		// Planned commands are not attempted after the owner's persistence
		// failure. Return the original error alongside canceled timeline rows.
		cancel()
	}
	rows, runErr := c.executeEvents(ctx, cfg, anchor, true)
	return rows, errors.Join(recordErr, runErr)
}

func cloneMonotonicProducerBinding(b MonotonicProducerBinding) MonotonicProducerBinding {
	b.Producer.ClockProbes = append([]MonotonicProducerProbe(nil), b.Producer.ClockProbes...)
	b.HostProbes = append([]MonotonicHostClockProbe(nil), b.HostProbes...)
	b.ClockErrorBoundNS = copyPointer(b.ClockErrorBoundNS)
	b.Anchor.Uncertainty = copyPointer(b.Anchor.Uncertainty)
	return b
}

func cloneProducerBinding(b ProducerBinding) ProducerBinding {
	b.Producer.ClockProbes = append([]ProducerProbe(nil), b.Producer.ClockProbes...)
	b.HostProbes = append([]HostClockProbe(nil), b.HostProbes...)
	b.ClockErrorBoundNS = copyPointer(b.ClockErrorBoundNS)
	b.Anchor.Uncertainty = copyPointer(b.Anchor.Uncertainty)
	return b
}
