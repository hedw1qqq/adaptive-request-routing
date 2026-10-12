package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/url"
	"runtime"
	"strings"
	"time"
	"unicode"

	"github.com/hedw1qqq/adaptive-request-routing/internal/health"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

var ErrServiceConfig = errors.New("service: invalid startup configuration")

type RouterStartup struct {
	HTTP              router.Config  `json:"http"`
	Policy            routing.Config `json:"policy"`
	Health            health.Config  `json:"health"`
	RoutingSeed       uint64         `json:"routing_seed"`
	RawBufferCapacity int            `json:"raw_buffer_capacity"`
	ObservationSeed   uint64         `json:"observation_seed"`
	TraceFraction     float64        `json:"trace_fraction"`
	Resources         ResourceConfig `json:"requested_resources"`
	ConfigSHA256      string         `json:"config_sha256"`
}
type ReplicaStartup struct {
	Pool              replica.Config `json:"pool"`
	RawBufferCapacity int            `json:"raw_buffer_capacity"`
	Resources         ResourceConfig `json:"requested_resources"`
	ConfigSHA256      string         `json:"config_sha256"`
	HTTPWriteTimeout  time.Duration  `json:"http_write_timeout_ns"`
}

func validStartupID(id string) bool {
	if !validControlID(id) || len(id) > 64 {
		return false
	}
	for _, r := range id {
		if unicode.IsControl(r) {
			return false
		}
	}
	return true
}

func (c Config) startupHash(run string) (string, error) {
	if !validStartupID(run) {
		return "", ErrServiceConfig
	}
	if err := c.Validate(); err != nil {
		return "", errors.Join(ErrServiceConfig, err)
	}
	seenURL := make(map[string]bool, len(c.Replicas.Endpoints))
	for _, e := range c.Replicas.Endpoints {
		if !validStartupID(e.ID) || strings.Contains(e.ID, "=") {
			return "", ErrServiceConfig
		}
		// Match the router's URL normalization before any startup artifacts.
		u, err := url.Parse(e.URL)
		if err != nil {
			return "", ErrServiceConfig
		}
		base := strings.TrimRight(u.String(), "/")
		if seenURL[base] {
			return "", ErrServiceConfig
		}
		seenURL[base] = true
	}
	b, err := json.Marshal(c)
	if err != nil {
		return "", errors.Join(ErrServiceConfig, err)
	}
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:]), nil
}

// RouterStartup creates an independent projection; initial states and timeline
// remain with the controller and never enter policy or health configuration.
func (c Config) RouterStartup(run string) (RouterStartup, error) {
	var s RouterStartup
	hash, err := c.startupHash(run)
	if err != nil {
		return s, err
	}
	s.Policy, err = c.RoutingConfig()
	if err != nil {
		return s, errors.Join(ErrServiceConfig, err)
	}
	deadline, _ := duration(c.Deadlines.RouterMS, time.Millisecond)
	dial, _ := duration(c.Deadlines.DialMS, time.Millisecond)
	s.HTTP = router.Config{RunID: run, Deadline: deadline, DialTimeout: dial, MaxInflight: c.Router.MaxInflight, RequestLimit: c.Router.RequestLimitBytes, WorkloadProfile: c.Workload.Profile, ResponseBytes: c.Workload.ResponseBytes}
	for _, e := range c.Replicas.Endpoints {
		s.HTTP.Endpoints = append(s.HTTP.Endpoints, router.Endpoint{ID: routing.ReplicaID(e.ID), URL: e.URL})
	}
	interval, _ := duration(c.Health.ProbeIntervalMS, time.Millisecond)
	timeout, _ := duration(c.Health.ProbeTimeoutMS, time.Millisecond)
	cooldown, _ := duration(c.Health.CooldownMS, time.Millisecond)
	s.Health = health.Config{Interval: interval, Timeout: timeout, Cooldown: cooldown, Failures: c.Health.Failures, Successes: c.Health.Successes, Seed: c.Seeds.Fault}
	s.RoutingSeed = c.Seeds.Routing
	s.RawBufferCapacity = c.Observations.RawBufferCapacity
	s.ObservationSeed = c.Observations.Seed
	s.TraceFraction = c.Observations.PairTraceFraction
	s.Resources, s.ConfigSHA256 = c.Resources.Router, hash
	return s, nil
}

func (c Config) ReplicaStartup(run, id string) (ReplicaStartup, error) {
	var s ReplicaStartup
	hash, err := c.startupHash(run)
	if err != nil {
		return s, err
	}
	known := false
	for _, e := range c.Replicas.Endpoints {
		known = known || e.ID == id
	}
	if !known {
		return s, ErrServiceConfig
	}
	w, err := c.ReplicaWorkload()
	if err != nil {
		return s, errors.Join(ErrServiceConfig, err)
	}
	s.Pool = replica.Config{ID: id, RunID: run, Workers: c.Replicas.Workers, QueueCapacity: c.Replicas.QueueCapacity, FaultSeed: c.Seeds.Fault, Workload: w}
	s.RawBufferCapacity = c.Observations.RawBufferCapacity
	s.Resources, s.ConfigSHA256 = c.Resources.Replica, hash
	deadline, _ := duration(c.Deadlines.RouterMS, time.Millisecond)
	s.HTTPWriteTimeout = deadline + time.Second
	return s, nil
}

func (s RouterStartup) WriteDiagnostic(w io.Writer) error {
	return writeServiceDiagnostic(w, "router", s.HTTP.RunID, nil, s)
}
func (s ReplicaStartup) WriteDiagnostic(w io.Writer) error {
	return writeServiceDiagnostic(w, "replica", s.Pool.RunID, &s.Pool.ID, s)
}

func writeServiceDiagnostic(w io.Writer, role, run string, id *string, startup any) error {
	b, err := json.Marshal(struct {
		SchemaVersion   int     `json:"schema_version"`
		ProtocolVersion int     `json:"protocol_version"`
		Kind            string  `json:"kind"`
		Role            string  `json:"role"`
		RunID           string  `json:"run_id"`
		ReplicaID       *string `json:"replica_id"`
		GOMAXPROCS      int     `json:"gomaxprocs"`
		Startup         any     `json:"startup"`
	}{1, 2, "service_configuration", role, run, id, runtime.GOMAXPROCS(0), startup})
	if err != nil || w == nil || len(b) > MaxConfigBytes {
		return ErrServiceConfig
	}
	line := append(append([]byte("ARR_SERVICE_CONFIG "), b...), '\n')
	n, err := w.Write(line)
	if err == nil && n != len(line) {
		err = io.ErrShortWrite
	}
	return err
}
