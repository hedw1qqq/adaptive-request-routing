package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if run(ctx, os.Args[1:], os.Getenv("ARR_CLOCK_TOKEN")) != nil {
		// Never echo flags, Env, upstream responses or auth credentials.
		fmt.Fprintln(os.Stderr, "clock relay failed")
		os.Exit(1)
	}
}
func validListen(address string) bool {
	host, port, err := net.SplitHostPort(address)
	if err != nil {
		return false
	}
	ip := net.ParseIP(host)
	n, err := strconv.Atoi(port)
	return err == nil && n >= 1024 && n <= 65535 && ip != nil && (ip.IsLoopback() || ip.IsUnspecified())
}
func run(parent context.Context, args []string, token string) error {
	flags := flag.NewFlagSet("clock-relay", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	run := flags.String("run-id", "", "owned run ID")
	probe := flags.String("probe-listen", "0.0.0.0:9082", "private container probe listener")
	control := flags.String("control-listen", "0.0.0.0:9083", "container control listener; publish on host loopback only")
	maximum := flags.Duration("max-duration", 30*time.Second, "bounded owner lifetime")
	source := flags.String("clock-source", "legacy", "explicit legacy or k6_go_monotonic_spike_v1 wire mode")
	if flags.Parse(args) != nil || flags.NArg() != 0 || !validListen(*probe) || !validListen(*control) || *probe == *control || *maximum <= 0 || *maximum > 15*time.Minute || *source != "legacy" && *source != "k6_go_monotonic_spike_v1" {
		return experiment.ErrClockRelay
	}
	ctx, cancel := context.WithTimeout(parent, *maximum)
	defer cancel()
	var relay *experiment.ClockRelay
	var err error
	if *source == "legacy" {
		relay, err = experiment.NewClockRelay(ctx, *run, token)
	} else {
		relay, err = experiment.NewMonotonicClockRelay(ctx, *run, token)
	}
	if err != nil {
		return err
	}
	defer relay.Close()
	probeListener, err := net.Listen("tcp", *probe)
	if err != nil {
		return experiment.ErrClockRelay
	}
	controlListener, err := net.Listen("tcp", *control)
	if err != nil {
		probeListener.Close()
		return experiment.ErrClockRelay
	}
	return serve(ctx, relay, probeListener, controlListener)
}
func serve(ctx context.Context, relay *experiment.ClockRelay, probe, control net.Listener) error {
	server := func(handler http.Handler) *http.Server {
		return &http.Server{Handler: handler, ReadHeaderTimeout: time.Second, ReadTimeout: time.Second, WriteTimeout: 2 * time.Second, IdleTimeout: time.Second, MaxHeaderBytes: 8 << 10, BaseContext: func(net.Listener) context.Context { return ctx }}
	}
	servers := []*http.Server{server(relay.ProbeHandler()), server(relay.ControlHandler())}
	ended := make(chan error, 2)
	go func() { ended <- servers[0].Serve(probe) }()
	go func() { ended <- servers[1].Serve(control) }()
	var result error
	joined := 0
	select {
	case <-ctx.Done():
	case err := <-ended:
		joined++
		if !errors.Is(err, http.ErrServerClosed) {
			result = experiment.ErrClockRelay
		}
	}
	_ = relay.Close()
	for _, s := range servers {
		cleanup, stop := context.WithTimeout(context.Background(), 3*time.Second)
		err := s.Shutdown(cleanup)
		stop()
		if err != nil {
			_ = s.Close()
			result = errors.Join(result, experiment.ErrClockRelay)
		}
	}
	for joined < 2 {
		if err := <-ended; !errors.Is(err, http.ErrServerClosed) {
			result = errors.Join(result, experiment.ErrClockRelay)
		}
		joined++
	}
	return result
}
