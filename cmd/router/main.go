package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
	"github.com/hedw1qqq/adaptive-request-routing/internal/health"
	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"io"
	"math"
	"net/http"
	"os"
	"os/signal"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := run(ctx, os.Args[1:], os.Stdout, os.Stderr); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

type endpointFlags []string

func (v *endpointFlags) String() string         { return strings.Join(*v, ",") }
func (v *endpointFlags) Set(value string) error { *v = append(*v, value); return nil }

func run(ctx context.Context, args []string, output, logs io.Writer) error {
	flags := flag.NewFlagSet("router", flag.ContinueOnError)
	flags.SetOutput(logs)
	version := flags.Bool("version", false, "print contract/toolchain versions")
	configPath := flags.String("config", "", "explicit resolved JSON/YAML; rejects experiment overrides")
	listen := flags.String("listen", "127.0.0.1:8080", "data listener")
	admin := flags.String("admin-listen", "127.0.0.1:9080", "health listener")
	policy := flags.String("policy", string(routing.RoundRobin), "registered policy ID (implemented policies only)")
	variant := flags.String("variant", string(routing.Default), "registered variant")
	seed := flags.Uint64("routing-seed", 1, "independent routing seed")
	rawBuffer := flags.Int("raw-buffer", 65536, "bounded router/trace JSONL queues")
	observationSeed := flags.Uint64("observation-seed", 1, "independent stateless trace sampling seed")
	traceFilePath := flags.String("trace-file", "", "new exclusive pair-trace JSONL file; empty disables pair traces")
	healthFilePath := flags.String("health-file", "", "new exclusive health transition JSONL file")
	traceFraction := flags.Float64("trace-rate", .01, "pair sampling fraction when trace-file is set")
	c := router.Config{}
	flags.StringVar(&c.RunID, "run-id", "manual", "run ID shared with replicas")
	flags.DurationVar(&c.Deadline, "deadline", 2*time.Second, "deadline from valid admission to terminal")
	flags.DurationVar(&c.DialTimeout, "dial-timeout", 200*time.Millisecond, "dial timeout included in deadline")
	flags.IntVar(&c.MaxInflight, "max-inflight", 4096, "global reservation cap")
	flags.IntVar(&c.RequestLimit, "request-limit", 4096, "maximum request bytes")
	flags.StringVar(&c.WorkloadProfile, "profile", "delay", "result validation: delay or cpu")
	flags.IntVar(&c.ResponseBytes, "response-bytes", 256, "expected delay result bytes")
	var endpoints endpointFlags
	flags.Var(&endpoints, "replica", "repeat ID=http://host:port (default replica-1=http://127.0.0.1:8081)")
	var admins endpointFlags
	flags.Var(&admins, "replica-admin", "repeat ID=http://admin-host:port (required for custom targets)")
	healthConfig := health.DefaultConfig()
	flags.DurationVar(&healthConfig.Interval, "probe-interval", 200*time.Millisecond, "readiness probe interval")
	flags.DurationVar(&healthConfig.Timeout, "probe-timeout", 100*time.Millisecond, "readiness probe timeout")
	flags.DurationVar(&healthConfig.Cooldown, "health-cooldown", 2*time.Second, "minimum DOWN duration")
	flags.IntVar(&healthConfig.Failures, "health-failures", 3, "consecutive active or passive failures")
	flags.IntVar(&healthConfig.Successes, "health-successes", 2, "consecutive post-cooldown readiness successes")
	flags.Uint64Var(&healthConfig.Seed, "health-seed", 1, "independent initial probe phase seed")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	configured, err := command.ConfigMode(flags, []string{"config", "run-id", "listen", "admin-listen", "replica-admin", "trace-file", "health-file"}, []string{"config", "run-id", "health-file"})
	if err != nil {
		return err
	}
	if *version {
		return command.VersionOnly("router", []string{"--version"}, output)
	}
	var config routing.Config
	var startup *experiment.RouterStartup
	writeTimeout := 3 * time.Second
	if configured {
		source, loadErr := experiment.LoadConfig(*configPath)
		if loadErr != nil {
			return loadErr
		}
		s, loadErr := source.RouterStartup(c.RunID)
		if loadErr != nil {
			return loadErr
		}
		if s.TraceFraction > 0 && *traceFilePath == "" {
			return errors.New("config mode requires trace file for nonzero sampling")
		}
		startup = &s
		c, config, healthConfig = s.HTTP, s.Policy, s.Health
		*seed, *rawBuffer, *observationSeed, *traceFraction = s.RoutingSeed, s.RawBufferCapacity, s.ObservationSeed, s.TraceFraction
		writeTimeout = c.Deadline + time.Second
	} else {
		config, err = routing.ConfigFor(routing.PolicyID(*policy), routing.Variant(*variant))
		if err != nil {
			return err
		}
		config.MaxInflight = c.MaxInflight
		config.FeedbackPenalty = c.Deadline
	}
	if math.IsNaN(*traceFraction) || math.IsInf(*traceFraction, 0) || *traceFraction < 0 || *traceFraction > 1 || *rawBuffer < 1 || *rawBuffer > 1048576 {
		return errors.New("invalid observation flags")
	}
	if !configured && len(endpoints) == 0 {
		endpoints = append(endpoints, "replica-1=http://127.0.0.1:8081")
		if len(admins) == 0 {
			admins = append(admins, "replica-1=http://127.0.0.1:9081")
		}
	}
	for _, value := range endpoints {
		id, address, ok := strings.Cut(value, "=")
		if !ok || strings.TrimSpace(id) == "" {
			return errors.New("replica must be ID=URL")
		}
		c.Endpoints = append(c.Endpoints, router.Endpoint{ID: routing.ReplicaID(id), URL: address})
	}
	replicas := make([]routing.Replica, 0, len(c.Endpoints))
	for _, e := range c.Endpoints {
		replicas = append(replicas, routing.Replica{ID: e.ID, InitiallyAvailable: true})
	}
	adminURLs := make(map[routing.ReplicaID]string, len(admins))
	knownIDs := make(map[routing.ReplicaID]bool, len(replicas))
	for _, replica := range replicas {
		knownIDs[replica.ID] = true
	}
	for _, value := range admins {
		id, address, ok := strings.Cut(value, "=")
		if !ok || !knownIDs[routing.ReplicaID(id)] {
			return errors.New("replica-admin must match a configured replica ID")
		}
		if _, exists := adminURLs[routing.ReplicaID(id)]; exists {
			return errors.New("duplicate replica-admin ID")
		}
		adminURLs[routing.ReplicaID(id)] = address
	}
	if len(adminURLs) != len(replicas) {
		return errors.New("explicit replica-admin URLs required for all custom targets")
	}
	runtimeObserver, err := observability.NewRuntimeObserver(c.RunID, "router", "")
	if err != nil {
		return err
	}
	b, err := routing.New(config, replicas, routing.Options{RoutingSeed: *seed})
	if err != nil {
		return err
	}
	var recorder *observability.Recorder
	m, err := health.New(healthConfig, b, health.Options{OnTransition: func(e health.Transition) {
		if recorder != nil {
			recorder.RecordHealth(e)
		}
	}})
	if err != nil {
		_ = b.Close(context.Background())
		return err
	}
	prober, err := health.NewHTTPProber(adminURLs, healthConfig.Timeout)
	if err != nil {
		_ = m.Close(context.Background())
		return err
	}
	defer prober.Close()
	if startup != nil {
		previous := runtime.GOMAXPROCS(startup.Resources.GOMAXPROCS)
		defer runtime.GOMAXPROCS(previous)
		if err = startup.WriteDiagnostic(logs); err != nil {
			return errors.Join(err, m.Close(context.Background()))
		}
	}
	var traceFile *os.File
	var healthFile *os.File
	var healthOutput io.Writer
	var traceOutput io.Writer
	closeTrace := func() error {
		var result error
		for _, file := range []*os.File{traceFile, healthFile} {
			if file != nil {
				result = errors.Join(result, file.Sync(), file.Close())
			}
		}
		return result
	}
	if *traceFilePath != "" {
		traceFile, err = os.OpenFile(*traceFilePath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			_ = m.Close(context.Background()) // no reservations yet
			return err
		}
		traceOutput = traceFile
	}
	if *healthFilePath != "" {
		healthFile, err = os.OpenFile(*healthFilePath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			_ = m.Close(context.Background()) // no reservations yet
			return errors.Join(err, closeTrace())
		}
		healthOutput = healthFile
	}
	effectiveTraceRate := *traceFraction
	if traceOutput == nil {
		effectiveTraceRate = 0
	}
	recorder, err = observability.NewRecorder(observability.RecorderConfig{RunID: c.RunID, StartedAt: time.Now(), FeedbackPenalty: c.Deadline, BufferCapacity: *rawBuffer, ObservationSeed: *observationSeed, TraceFraction: effectiveTraceRate}, output, traceOutput, healthOutput)
	if err != nil {
		_ = m.Close(context.Background()) // no reservations yet
		return errors.Join(err, closeTrace())
	}
	var completionErrors atomic.Uint64
	metrics, err := observability.NewRouterMetrics(m, recorder)
	if err != nil {
		_ = m.Close(context.Background()) // no reservations yet
		return errors.Join(err, recorder.Close(context.Background()), closeTrace())
	}
	h, err := router.New(c, m, router.Options{OnTerminal: func(event router.Terminal) {
		recorder.Record(event)
		metrics.RecordRouter(event)
		if event.CompleteError != nil {
			completionErrors.Add(1)
		}
	}})
	if err != nil {
		_ = m.Close(context.Background())
		return errors.Join(err, recorder.Close(context.Background()), closeTrace())
	}
	_, _ = fmt.Fprintf(logs, "router run=%s policy=%s variant=%s targets=%d seed=%d\n", c.RunID, config.PolicyID, config.Variant, len(c.Endpoints), *seed)
	runtimeCtx, stop := context.WithCancel(ctx)
	defer stop()
	healthDone := make(chan error, 1)
	go func() {
		err := m.Run(runtimeCtx, prober.Probe)
		healthDone <- err
		if err != nil {
			stop()
		}
	}()
	adminHandler := http.NewServeMux()
	adminHandler.Handle("GET /admin/v1/runtime", runtimeObserver.Handler())
	adminHandler.Handle("GET /metrics", metrics.Handler())
	adminHandler.Handle("/", h.AdminHandler())
	err = command.ServePairWithTimeout(runtimeCtx, *listen, *admin, h, adminHandler, logs, writeTimeout)
	stop()
	healthErr := <-healthDone
	h.CloseIdleConnections()
	closeCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	drainErr := m.Close(closeCtx)
	observationErr := recorder.Close(closeCtx)
	traceErr := closeTrace()
	_, _ = fmt.Fprintf(logs, "raw recorded=%d dropped=%d write_errors=%d invalid=%d age_active=%d age_changes_winner=%d\n", recorder.Recorded(), recorder.Dropped(), recorder.WriteErrors(), recorder.Invalid(), recorder.AgeActive(), recorder.AgeChangesWinner())
	if completionErrors.Load() > 0 {
		return errors.Join(err, healthErr, drainErr, observationErr, traceErr, errors.New("router accounting completion errors"))
	}
	return errors.Join(err, healthErr, drainErr, observationErr, traceErr)
}
