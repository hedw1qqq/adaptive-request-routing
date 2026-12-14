package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"github.com/hedw1qqq/adaptive-request-routing/internal/eventlog"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
	"github.com/hedw1qqq/adaptive-request-routing/internal/observability"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"io"
	"net/http"
	"os"
	"os/signal"
	"runtime"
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

func run(ctx context.Context, args []string, output, logs io.Writer) error {
	flags := flag.NewFlagSet("replica", flag.ContinueOnError)
	flags.SetOutput(logs)
	version := flags.Bool("version", false, "print contract/toolchain versions")
	configPath := flags.String("config", "", "explicit resolved JSON/YAML; rejects experiment overrides")
	data := flags.String("listen", "127.0.0.1:8081", "data listener")
	admin := flags.String("admin-listen", "127.0.0.1:9081", "control/health listener")
	c := replica.Config{}
	flags.StringVar(&c.ID, "id", "replica-1", "replica ID")
	flags.StringVar(&c.RunID, "run-id", "manual", "run ID (fresh process per run)")
	flags.IntVar(&c.Workers, "workers", 4, "fixed workers")
	flags.IntVar(&c.QueueCapacity, "queue", 64, "waiting FIFO capacity")
	flags.Uint64Var(&c.FaultSeed, "fault-seed", 1, "deterministic fault seed")
	w := &c.Workload
	flags.StringVar(&w.Profile, "profile", "delay", "delay or cpu")
	flags.StringVar(&w.Distribution, "distribution", "deterministic", "deterministic or mixture")
	flags.DurationVar(&w.Mean, "mean", 10*time.Millisecond, "base mean demand")
	flags.DurationVar(&w.Short, "short", 10*time.Millisecond, "short demand")
	flags.DurationVar(&w.Long, "long", 10*time.Millisecond, "long demand")
	flags.Float64Var(&w.LongFraction, "long-fraction", 0, "long-class probability")
	flags.IntVar(&w.ResponseBytes, "response-bytes", 256, "delay result bytes")
	flags.Uint64Var(&w.CPUIterations, "cpu-iterations", 0, "fixed operations at mean demand, required for CPU")
	flags.Uint64Var(&w.Seed, "workload-seed", 1, "work_index demand seed")
	pause := flags.Bool("research-pause", false, "enable delay pause control on isolated admin listener")
	rawBuffer := flags.Int("raw-buffer", 65536, "bounded raw event queue")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	configured, err := command.ConfigMode(flags, []string{"config", "run-id", "id", "listen", "admin-listen", "research-pause"}, []string{"config", "run-id", "id"})
	if err != nil {
		return err
	}
	if *version {
		return command.VersionOnly("replica", []string{"--version"}, output)
	}
	writeTimeout := 3 * time.Second
	if configured {
		source, loadErr := experiment.LoadConfig(*configPath)
		if loadErr != nil {
			return loadErr
		}
		s, loadErr := source.ReplicaStartup(c.RunID, c.ID)
		if loadErr != nil {
			return loadErr
		}
		c, *rawBuffer = s.Pool, s.RawBufferCapacity
		writeTimeout = s.HTTPWriteTimeout
		previous := runtime.GOMAXPROCS(s.Resources.GOMAXPROCS)
		defer runtime.GOMAXPROCS(previous)
		if err = s.WriteDiagnostic(logs); err != nil {
			return err
		}
	}
	if output == nil || *rawBuffer < 1 {
		return errors.New("invalid event writer")
	}
	var writer *eventlog.Writer[replica.Event]
	var metrics *observability.Metrics
	p, err := replica.New(c, replica.Options{ResearchPause: *pause, OnTerminal: func(event replica.Event) {
		writer.Submit(event)
		if metrics != nil {
			metrics.RecordReplica(event)
		}
	}})
	if err != nil {
		return err
	}
	// Startup marker is written before any listener/readiness or async stdout
	// writer. Failure cannot turn into a running but uncorrelated replica.
	if err := json.NewEncoder(output).Encode(p.Boot()); err != nil {
		return errors.Join(err, p.Close(context.Background()))
	}
	writer, err = eventlog.New[replica.Event](output, *rawBuffer)
	if err != nil {
		return errors.Join(err, p.Close(context.Background()))
	}
	metrics, err = observability.NewReplicaMetrics(p, routing.ReplicaID(c.ID), writer)
	if err != nil {
		_ = p.Close(context.Background()) // no requests served yet
		return errors.Join(err, writer.Close(context.Background()))
	}
	_, _ = fmt.Fprintf(logs, "replica id=%s run=%s workers=%d queue=%d profile=%s seed=%d\n", c.ID, c.RunID, c.Workers, c.QueueCapacity, w.Profile, w.Seed)
	adminHandler := http.NewServeMux()
	runtimeObserver, err := observability.NewRuntimeObserver(c.RunID, c.ID, p.Boot().BootID)
	if err != nil {
		return errors.Join(err, p.Close(context.Background()), writer.Close(context.Background()))
	}
	adminHandler.Handle("GET /admin/v1/runtime", runtimeObserver.Handler())
	adminHandler.Handle("GET /metrics", metrics.Handler())
	adminHandler.Handle("/", replica.AdminHandler(p))
	if *pause {
		stopClose := context.AfterFunc(ctx, func() { _ = p.Close(context.Background()) })
		defer stopClose()
	}
	err = command.ServePairWithTimeout(ctx, *data, *admin, replica.DataHandler(p), adminHandler, logs, writeTimeout)
	closeCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	poolErr := p.Close(closeCtx)
	writerErr := writer.Close(closeCtx)
	var lifecycleErr error
	// A failed listener or HTTP shutdown does not prove handler quiescence.
	// Keep its boot unclosed rather than certify an unsafe terminal boundary.
	if err == nil && poolErr == nil && !errors.Is(writerErr, context.Canceled) && !errors.Is(writerErr, context.DeadlineExceeded) {
		lifecycleErr = json.NewEncoder(output).Encode(p.ShutdownRecord(writer.Dropped(), writer.WriteErrors()))
	}
	_, _ = fmt.Fprintf(logs, "raw dropped=%d write_errors=%d\n", writer.Dropped(), writer.WriteErrors())
	return errors.Join(err, poolErr, writerErr, lifecycleErr)
}
