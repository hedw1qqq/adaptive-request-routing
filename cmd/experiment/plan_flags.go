package main

import (
	"errors"
	"flag"
	"fmt"
	"strconv"
	"strings"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

type planFlagValues struct {
	n, warmup, drain, cooldown *int
	seed                       *uint64
	mode, registration, rates  *string
}

func addPlanFlags(f *flag.FlagSet) planFlagValues {
	return planFlagValues{
		n:            f.Int("primary-blocks", 10, "budget primary blocks: 10 or 20"),
		warmup:       f.Int("warmup-seconds", 90, "warmup phase budget per workload run"),
		drain:        f.Int("drain-seconds", 5, "drain phase budget per workload run"),
		cooldown:     f.Int("cooldown-seconds", 30, "cooldown phase budget per workload run"),
		seed:         f.Uint64("order-seed", 300000, "separate schedule order seed"),
		mode:         f.String("mode", "budget", "budget or registered; registered requires --registration"),
		registration: f.String("registration", "", "strict JSON registration file"),
		rates:        f.String("e09-rates", "0.8,1,1.2", "budget E09 alphas, three comma-separated increasing values"),
	}
}
func (p planFlagValues) options(f *flag.FlagSet) (experiment.PlanOptions, error) {
	switch experiment.PlanMode(*p.mode) {
	case experiment.Registered:
		if *p.registration == "" {
			return experiment.PlanOptions{}, errors.New("registered mode requires --registration")
		}
		conflicting := false
		f.Visit(func(f *flag.Flag) {
			switch f.Name {
			case "primary-blocks", "warmup-seconds", "drain-seconds", "cooldown-seconds", "order-seed", "e09-rates":
				conflicting = true
			}
		})
		if conflicting {
			return experiment.PlanOptions{}, errors.New("registered parameters come from the file; budget flags are forbidden")
		}
		verified, err := experiment.LoadRegistration(*p.registration)
		if err != nil {
			return experiment.PlanOptions{}, err
		}
		return verified.Options(), nil
	case experiment.Budget:
		if *p.registration != "" {
			return experiment.PlanOptions{}, errors.New("--registration requires --mode registered")
		}
		rates := []float64{}
		for _, value := range strings.Split(*p.rates, ",") {
			rate, err := strconv.ParseFloat(strings.TrimSpace(value), 64)
			if err != nil {
				return experiment.PlanOptions{}, fmt.Errorf("invalid E09 rate: %w", err)
			}
			rates = append(rates, rate)
		}
		return experiment.PlanOptions{PrimaryBlocks: *p.n, WarmupSeconds: *p.warmup, DrainSeconds: *p.drain, CooldownSeconds: *p.cooldown, OrderSeed: *p.seed, E09Rates: rates, Mode: experiment.Budget}, nil
	default:
		return experiment.PlanOptions{}, errors.New("unknown plan mode")
	}
}
