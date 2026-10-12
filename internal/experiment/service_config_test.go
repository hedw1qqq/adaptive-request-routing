package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func serviceFixture(t *testing.T) Config {
	t.Helper()
	c, err := DecodeConfig(fixtureConfig(t), ".json")
	if err != nil {
		t.Fatal(err)
	}
	c.Seeds.Workload, c.Seeds.Routing, c.Seeds.Fault = ^uint64(0), 98765, 43210
	c.Replicas.Workers, c.Replicas.QueueCapacity = 2, 0
	c.Workload.MeanServiceMS, c.Workload.ShortMS, c.Workload.LongMS = 17, 17, 17
	c.Workload.ResponseBytes = 73
	c.Deadlines.RouterMS, c.Deadlines.DialMS, c.Deadlines.ClientMS = 4010, 77, 4500
	c.Router.MaxInflight, c.Router.RequestLimitBytes = 23, 1234
	c.Health.ProbeIntervalMS, c.Health.ProbeTimeoutMS, c.Health.CooldownMS = 311, 41, 911
	c.Health.Failures, c.Health.Successes = 4, 3
	c.Observations.RawBufferCapacity, c.Observations.Seed, c.Observations.PairTraceFraction = 117, ^uint64(0), .7
	c.Policy = PolicyConfig{TauFastMS: 113, TauSlowMS: 919, PriorMS: 7, MinMS: .002, Epsilon: .13, Beta: .8}
	return c
}

func TestServiceStartupPreservesExplicitSettings(t *testing.T) {
	c := serviceFixture(t)
	r, err := c.RouterStartup("startup_fixture")
	if err != nil {
		t.Fatal(err)
	}
	if r.HTTP.RunID != "startup_fixture" || r.HTTP.Deadline != 4010*time.Millisecond || r.HTTP.DialTimeout != 77*time.Millisecond || r.HTTP.MaxInflight != 23 || r.HTTP.RequestLimit != 1234 || r.HTTP.ResponseBytes != 73 || r.HTTP.WorkloadProfile != "delay" || len(r.HTTP.Endpoints) != 4 || r.HTTP.Endpoints[2].URL != "http://replica-3:8080" {
		t.Fatal(r.HTTP)
	}
	if r.Policy.DAE == nil || *r.Policy.DAE != (routing.DAEConfig{TauFast: 113 * time.Millisecond, TauSlow: 919 * time.Millisecond, Prior: 7 * time.Millisecond, Min: 2 * time.Microsecond, Epsilon: .13, Beta: .8}) || r.Policy.FeedbackPenalty != 4010*time.Millisecond || r.Policy.MaxInflight != 23 || r.RoutingSeed != 98765 {
		t.Fatal(r.Policy)
	}
	if r.Health.Interval != 311*time.Millisecond || r.Health.Timeout != 41*time.Millisecond || r.Health.Cooldown != 911*time.Millisecond || r.Health.Failures != 4 || r.Health.Successes != 3 || r.Health.Seed != 43210 || r.RawBufferCapacity != 117 || r.ObservationSeed != ^uint64(0) || r.TraceFraction != .7 || r.Resources != c.Resources.Router {
		t.Fatal(r)
	}
	p, err := c.ReplicaStartup("startup_fixture", "replica-3")
	if err != nil {
		t.Fatal(err)
	}
	if p.Pool.ID != "replica-3" || p.Pool.RunID != "startup_fixture" || p.Pool.Workers != 2 || p.Pool.QueueCapacity != 0 || p.Pool.FaultSeed != 43210 || p.Pool.Workload.Seed != ^uint64(0) || p.Pool.Workload.Mean != 17*time.Millisecond || p.Pool.Workload.Short != 17*time.Millisecond || p.Pool.Workload.ResponseBytes != 73 || p.RawBufferCapacity != 117 || p.Resources != c.Resources.Replica || p.HTTPWriteTimeout != 5010*time.Millisecond {
		t.Fatal(p)
	}
	canonical, _ := json.Marshal(c)
	hash := sha256.Sum256(canonical)
	if r.ConfigSHA256 != hex.EncodeToString(hash[:]) || p.ConfigSHA256 != r.ConfigSHA256 {
		t.Fatal("config hashes differ")
	}
	c.Replicas.Endpoints[0].URL = "http://changed:9"
	if r.HTTP.Endpoints[0].URL != "http://replica-1:8080" {
		t.Fatal("mutable source alias")
	}
}

type startupShortWriter struct{}

func (startupShortWriter) Write(b []byte) (int, error) { return len(b) - 1, nil }

func TestServiceDiagnosticRejectsShortWrite(t *testing.T) {
	c := serviceFixture(t)
	r, err := c.RouterStartup("short_write")
	if err != nil {
		t.Fatal(err)
	}
	p, err := c.ReplicaStartup("short_write", "replica-1")
	if err != nil {
		t.Fatal(err)
	}
	for _, write := range []func(io.Writer) error{r.WriteDiagnostic, p.WriteDiagnostic} {
		if err := write(startupShortWriter{}); !errors.Is(err, io.ErrShortWrite) {
			t.Fatalf("short write accepted: %v", err)
		}
		if err := write(nil); !errors.Is(err, ErrServiceConfig) {
			t.Fatalf("nil writer accepted: %v", err)
		}
	}
}

func TestServiceStartupVariantsAndZeros(t *testing.T) {
	for _, pair := range []struct {
		policy  routing.PolicyID
		variant routing.Variant
	}{
		{routing.RoundRobin, routing.Default}, {routing.Random, routing.Default}, {routing.LeastInflight, routing.Default}, {routing.P2CLIF, routing.Default},
		{routing.P2CEWMA, routing.Default}, {routing.P2CPeakEWMA, routing.Default}, {routing.P2CPeakEWMA, routing.WithAge}, {routing.P2CPeakEWMA, routing.NoExplore},
		{routing.P2CDAE, routing.Default}, {routing.P2CDAE, routing.NoAge}, {routing.P2CDAE, routing.Single}, {routing.P2CDAE, routing.NoExplore},
	} {
		c := serviceFixture(t)
		policy, err := routing.ConfigFor(pair.policy, pair.variant)
		if err != nil {
			t.Fatal(err)
		}
		c.Algorithm, c.Variant, c.Policy = pair.policy, pair.variant, policyParameters(policy)
		c.Observations.PairTraceFraction = 0
		r, err := c.RouterStartup("zeros")
		if err != nil || r.Policy.PolicyID != pair.policy || r.Policy.Variant != pair.variant || r.TraceFraction != 0 {
			t.Fatal(pair, r, err)
		}
		if r.Policy.DAE != nil && ((pair.variant == routing.NoAge && r.Policy.DAE.Beta != 0) || (pair.variant == routing.NoExplore && r.Policy.DAE.Epsilon != 0)) {
			t.Fatal("zero changed", r.Policy)
		}
	}
}

func TestServiceStartupRejectsInvalidIdentityAndHealth(t *testing.T) {
	c := serviceFixture(t)
	for _, run := range []string{"", " ", "bad\nrun", string([]byte{255}), strings.Repeat("я", 33)} {
		if _, err := c.RouterStartup(run); err == nil {
			t.Fatal("bad run accepted")
		}
		if _, err := c.ReplicaStartup(run, "replica-1"); err == nil {
			t.Fatal("bad replica run accepted")
		}
	}
	if _, err := c.ReplicaStartup("valid", "foreign"); err == nil {
		t.Fatal("foreign replica accepted")
	}
	c.Health.ProbeTimeoutMS = c.Health.ProbeIntervalMS
	if err := c.Validate(); err == nil {
		t.Fatal("health timeout equality accepted by loader")
	}
}

func TestServiceStartupRejectsUnusableMembership(t *testing.T) {
	for _, kind := range []string{"url_alias", "id_delimiter"} {
		t.Run(kind, func(t *testing.T) {
			c := serviceFixture(t)
			if kind == "url_alias" {
				c.Replicas.Endpoints[1].URL = c.Replicas.Endpoints[0].URL + "/"
			} else {
				c.Replicas.Endpoints[0].ID = "replica=1"
				c.InitialStates[0].ReplicaID = "replica=1"
			}
			if err := c.Validate(); err != nil {
				t.Fatal("fixture is not loader-valid", err)
			}
			if _, err := c.RouterStartup("unusable"); !errors.Is(err, ErrServiceConfig) {
				t.Fatalf("unusable router membership accepted: %v", err)
			}
			if _, err := c.ReplicaStartup("unusable", c.Replicas.Endpoints[0].ID); !errors.Is(err, ErrServiceConfig) {
				t.Fatalf("unusable replica membership accepted: %v", err)
			}
		})
	}
}
