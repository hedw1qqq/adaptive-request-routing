package routing_test

import (
	"errors"
	"math"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestDefaultConfigurations(t *testing.T) {
	for _, p := range []routing.PolicyID{routing.RoundRobin, routing.Random, routing.LeastInflight,
		routing.P2CLIF, routing.P2CEWMA, routing.P2CPeakEWMA, routing.P2CDAE} {
		c := routing.DefaultConfig(p)
		if err := c.Validate(); err != nil {
			t.Fatalf("%s: %v", p, err)
		}
		if c.MaxInflight != 4096 || c.FeedbackPenalty != 2*time.Second {
			t.Fatal(c)
		}
	}
}

func TestInvalidConfigurations(t *testing.T) {
	for _, change := range []func(*routing.Config){
		func(c *routing.Config) { c.PolicyID = "unknown" },
		func(c *routing.Config) { c.MaxInflight = 0 },
		func(c *routing.Config) { c.Variant = routing.WithAge },
		func(c *routing.Config) { c.FeedbackPenalty = 0 },
		func(c *routing.Config) { c.EWMA = &routing.EWMAConfig{} },
		func(c *routing.Config) { c.DAE.Beta = math.NaN() },
		func(c *routing.Config) { c.DAE.TauFast = 10 * time.Second },
		func(c *routing.Config) { c.DAE.Min = c.DAE.Prior + 1 },
		func(c *routing.Config) { c.Variant = routing.NoAge },
	} {
		c := routing.DefaultConfig(routing.P2CDAE)
		change(&c)
		if !errors.Is(c.Validate(), routing.ErrInvalidConfig) {
			t.Fatalf("accepted %+v", c)
		}
	}
}

func TestVariants(t *testing.T) {
	for _, v := range []routing.Variant{routing.Default, routing.NoAge, routing.Single, routing.NoExplore} {
		c, err := routing.ConfigFor(routing.P2CDAE, v)
		if err != nil || c.Validate() != nil {
			t.Fatalf("%s: %v", v, err)
		}
	}
	for _, v := range []routing.Variant{routing.Default, routing.WithAge, routing.NoExplore} {
		c, err := routing.ConfigFor(routing.P2CPeakEWMA, v)
		if err != nil || c.Validate() != nil {
			t.Fatalf("%s: %v", v, err)
		}
	}
	if _, err := routing.ConfigFor(routing.Random, routing.NoAge); !errors.Is(err, routing.ErrInvalidConfig) {
		t.Fatal(err)
	}
	base := routing.DefaultConfig(routing.P2CDAE)
	noage, _ := routing.ConfigFor(routing.P2CDAE, routing.NoAge)
	if *base.DAE == *noage.DAE {
		t.Fatal("beta should differ")
	}
	noage.DAE.Beta = base.DAE.Beta
	if *base.DAE != *noage.DAE {
		t.Fatal("ablation differs beyond beta")
	}
}
