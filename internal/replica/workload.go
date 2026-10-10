package replica

import (
	"context"
	"errors"
	"fmt"
	"math"
	"strings"
	"time"
)

type Workload struct {
	Profile, Distribution string
	Mean, Short, Long     time.Duration
	LongFraction          float64
	ResponseBytes         int
	CPUIterations         uint64
	Seed                  uint64
}

// mix64 is SplitMix64's stateless finalizer with its published increment. All
// arithmetic wraps uint64; class assignment depends only on seed/work_index.
func mix64(x uint64) uint64 {
	x += 0x9e3779b97f4a7c15
	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9
	x = (x ^ (x >> 27)) * 0x94d049bb133111eb
	return x ^ (x >> 31)
}
func uniform(x uint64) float64 { return float64(x>>11) * (1.0 / (1 << 53)) }

func (w Workload) Validate() error {
	if (w.Profile != "delay" && w.Profile != "cpu") || (w.Distribution != "deterministic" && w.Distribution != "mixture") || w.Mean <= 0 || w.Short <= 0 || w.Long <= 0 || w.ResponseBytes < 1 || w.ResponseBytes > 4096 || math.IsNaN(w.LongFraction) || w.LongFraction < 0 || w.LongFraction > 1 {
		return errors.New("invalid workload")
	}
	if (w.Profile == "cpu") != (w.CPUIterations > 0) {
		return errors.New("fixed CPU iterations/profile mismatch")
	}
	if w.Distribution == "deterministic" {
		if w.LongFraction != 0 || w.Short != w.Mean {
			return errors.New("invalid deterministic demand")
		}
	} else {
		mean := (1-w.LongFraction)*float64(w.Short) + w.LongFraction*float64(w.Long)
		if math.Abs(mean-float64(w.Mean)) > 1 {
			return errors.New("invalid mixture mean")
		}
	}
	return w.CheckMultiplier(1)
}

func (w Workload) Class(index uint64) string {
	if w.Distribution == "mixture" && uniform(mix64(w.Seed+mix64(index))) < w.LongFraction {
		return "long"
	}
	return "short"
}

func (w Workload) CheckMultiplier(multiplier float64) error {
	if math.IsNaN(multiplier) || math.IsInf(multiplier, 0) || multiplier <= 0 {
		return errors.New("invalid multiplier")
	}
	for _, duration := range []time.Duration{w.Short, w.Long} {
		effective := float64(duration) * multiplier
		if effective < 1 || math.IsInf(effective, 0) || effective >= float64(math.MaxInt64) {
			return errors.New("effective duration not representable")
		}
	}
	if w.Profile == "cpu" {
		// Class-specific demand is a fixed operation count, never a wall-clock loop.
		for _, duration := range []time.Duration{w.Short, w.Long} {
			count := float64(w.CPUIterations) * float64(duration) / float64(w.Mean) * multiplier
			if count < 1 || math.IsInf(count, 0) || count >= float64(^uint64(0)) {
				return errors.New("effective CPU work not representable")
			}
		}
	}
	return nil
}

func (w Workload) Execute(ctx context.Context, index uint64, multiplier float64) (string, error) {
	if err := ctx.Err(); err != nil {
		return "", err
	}
	duration := w.Short
	if w.Class(index) == "long" {
		duration = w.Long
	}
	if w.Profile == "delay" {
		timer := time.NewTimer(time.Duration(math.Round(float64(duration) * multiplier)))
		defer timer.Stop()
		select {
		case <-ctx.Done():
			return "", ctx.Err()
		case <-timer.C:
			return strings.Repeat("x", w.ResponseBytes), nil
		}
	}
	count := uint64(math.Ceil(float64(w.CPUIterations) * float64(duration) / float64(w.Mean) * multiplier))
	checksum := w.Seed ^ index
	for i := uint64(0); i < count; i++ {
		if i%1024 == 0 {
			if err := ctx.Err(); err != nil {
				return "", err
			}
		}
		checksum = mix64(checksum + i)
	}
	return fmt.Sprintf("%016x", checksum), nil
}
