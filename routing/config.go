// Package routing selects replicas and owns request reservations. Transport,
// active health probes, and workload information belong to its caller.
package routing

import (
	"errors"
	"fmt"
	"math"
	"time"
)

// PolicyID identifies an algorithm. Variant identifies an ablation of it.
type PolicyID string
type Variant string

const (
	RoundRobin    PolicyID = "round_robin"
	Random        PolicyID = "random"
	LeastInflight PolicyID = "least_inflight"
	P2CLIF        PolicyID = "p2c_lif"
	P2CEWMA       PolicyID = "p2c_ewma"
	P2CPeakEWMA   PolicyID = "p2c_peak_ewma"
	P2CDAE        PolicyID = "p2c_dae"
	Default       Variant  = "default"
	NoAge         Variant  = "no_age"
	Single        Variant  = "single"
	NoExplore     Variant  = "no_explore"
	WithAge       Variant  = "with_age"
)

// Stable sentinel errors can be inspected with errors.Is.
var (
	ErrInvalidConfig    = errors.New("routing: invalid configuration")
	ErrNoHealthy        = errors.New("routing: no healthy replicas")
	ErrOverloaded       = errors.New("routing: admission limit reached")
	ErrClosed           = errors.New("routing: closed")
	ErrUnknownReplica   = errors.New("routing: unknown replica")
	ErrForeignLease     = errors.New("routing: foreign or nil lease")
	ErrAlreadyCompleted = errors.New("routing: lease already completed")
	ErrInvalidOutcome   = errors.New("routing: invalid outcome")
	ErrClock            = errors.New("routing: nonmonotonic or zero clock")
)

// Config is copied by New; only the selected algorithm's parameter group is set.
type Config struct {
	PolicyID        PolicyID
	Variant         Variant
	MaxInflight     int
	FeedbackPenalty time.Duration
	EWMA            *EWMAConfig
	Peak            *PeakConfig
	DAE             *DAEConfig
}

type EWMAConfig struct {
	Tau, Prior, Min time.Duration
	Epsilon         float64
}
type PeakConfig struct {
	Tau           time.Duration
	Epsilon, Beta float64
}
type DAEConfig struct {
	TauFast, TauSlow, Prior, Min time.Duration
	Epsilon, Beta                float64
}

// DefaultConfig returns explicit protocol 2 defaults. Validate rejects unknown IDs.
func DefaultConfig(policy PolicyID) Config {
	c := Config{PolicyID: policy, Variant: Default, MaxInflight: 4096, FeedbackPenalty: 2 * time.Second}
	switch policy {
	case P2CEWMA:
		c.EWMA = &EWMAConfig{Tau: 2 * time.Second, Prior: 10 * time.Millisecond, Min: time.Microsecond, Epsilon: .02}
	case P2CPeakEWMA:
		c.Peak = &PeakConfig{Tau: 5 * time.Second, Epsilon: .02}
	case P2CDAE:
		c.DAE = &DAEConfig{TauFast: 500 * time.Millisecond, TauSlow: 5 * time.Second, Prior: 10 * time.Millisecond, Min: time.Microsecond, Epsilon: .02, Beta: .5}
	}
	return c
}

// ConfigFor applies only a registered variant's changes to explicit defaults.
func ConfigFor(policy PolicyID, variant Variant) (Config, error) {
	c := DefaultConfig(policy)
	c.Variant = variant
	switch variant {
	case NoAge:
		if c.DAE != nil {
			c.DAE.Beta = 0
		}
	case Single:
		if c.DAE != nil {
			c.DAE.TauSlow = c.DAE.TauFast
		}
	case NoExplore:
		if c.DAE != nil {
			c.DAE.Epsilon = 0
		}
		if c.Peak != nil {
			c.Peak.Epsilon = 0
		}
	case WithAge:
		if c.Peak != nil {
			c.Peak.Beta = .5
		}
	}
	return c, c.Validate()
}

func unit(x float64) bool      { return !math.IsNaN(x) && !math.IsInf(x, 0) && x >= 0 && x <= 1 }
func bad(message string) error { return fmt.Errorf("%w: %s", ErrInvalidConfig, message) }

// Validate checks ranges, applicable groups, and variant invariants; it sets no defaults.
func (c Config) Validate() error {
	if c.MaxInflight < 1 || c.FeedbackPenalty <= 0 {
		return bad("invalid admission/penalty")
	}
	switch c.PolicyID {
	case RoundRobin, Random, LeastInflight, P2CLIF:
		if c.Variant != Default || c.EWMA != nil || c.Peak != nil || c.DAE != nil {
			return bad("simple policy parameters")
		}
	case P2CEWMA:
		p := c.EWMA
		if c.Variant != Default || p == nil || c.Peak != nil || c.DAE != nil {
			return bad("EWMA group/variant")
		}
		if p.Tau <= 0 || p.Min <= 0 || p.Prior < p.Min || !unit(p.Epsilon) {
			return bad("EWMA ranges")
		}
	case P2CPeakEWMA:
		p := c.Peak
		if p == nil || c.EWMA != nil || c.DAE != nil {
			return bad("Peak group")
		}
		if p.Tau <= 0 || !unit(p.Epsilon) || !unit(p.Beta) {
			return bad("Peak ranges")
		}
		switch c.Variant {
		case Default:
			if p.Beta != 0 {
				return bad("plain Peak beta")
			}
		case NoExplore:
			if p.Beta != 0 || p.Epsilon != 0 {
				return bad("Peak no_explore")
			}
		case WithAge:
		default:
			return bad("Peak variant")
		}
	case P2CDAE:
		p := c.DAE
		if p == nil || c.EWMA != nil || c.Peak != nil {
			return bad("DAE group")
		}
		if p.TauFast <= 0 || p.TauSlow < p.TauFast || p.Min <= 0 || p.Prior < p.Min || !unit(p.Epsilon) || !unit(p.Beta) {
			return bad("DAE ranges")
		}
		switch c.Variant {
		case Default:
		case NoAge:
			if p.Beta != 0 {
				return bad("no_age beta")
			}
		case Single:
			if p.TauSlow != p.TauFast {
				return bad("single timescales")
			}
		case NoExplore:
			if p.Epsilon != 0 {
				return bad("DAE no_explore")
			}
		default:
			return bad("DAE variant")
		}
	default:
		return bad("unknown policy")
	}
	return nil
}
