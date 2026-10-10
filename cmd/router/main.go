package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"io"
	"os"
	"os/signal"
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
	listen := flags.String("listen", "127.0.0.1:8080", "data listener")
	admin := flags.String("admin-listen", "127.0.0.1:9080", "health listener")
	policy := flags.String("policy", string(routing.RoundRobin), "registered policy ID (implemented policies only)")
	variant := flags.String("variant", string(routing.Default), "registered variant")
	seed := flags.Uint64("routing-seed", 1, "independent routing seed")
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
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *version {
		return command.VersionOnly("router", []string{"--version"}, output)
	}
	config, err := routing.ConfigFor(routing.PolicyID(*policy), routing.Variant(*variant))
	if err != nil {
		return err
	}
	config.MaxInflight = c.MaxInflight
	if len(endpoints) == 0 {
		endpoints = append(endpoints, "replica-1=http://127.0.0.1:8081")
	}
	replicas := make([]routing.Replica, 0, len(endpoints))
	for _, value := range endpoints {
		id, address, ok := strings.Cut(value, "=")
		if !ok || strings.TrimSpace(id) == "" {
			return errors.New("replica must be ID=URL")
		}
		c.Endpoints = append(c.Endpoints, router.Endpoint{ID: routing.ReplicaID(id), URL: address})
		replicas = append(replicas, routing.Replica{ID: routing.ReplicaID(id), InitiallyAvailable: true})
	}
	b, err := routing.New(config, replicas, routing.Options{RoutingSeed: *seed})
	if err != nil {
		return err
	}
	var completionErrors atomic.Uint64
	h, err := router.New(c, b, router.Options{OnTerminal: func(event router.Terminal) {
		if event.CompleteError != nil {
			completionErrors.Add(1)
		}
	}})
	if err != nil {
		_ = b.Close(context.Background())
		return err
	}
	_, _ = fmt.Fprintf(logs, "router run=%s policy=%s variant=%s targets=%d seed=%d\n", c.RunID, config.PolicyID, config.Variant, len(c.Endpoints), *seed)
	err = command.ServePair(ctx, *listen, *admin, h, h.AdminHandler(), logs)
	h.CloseIdleConnections()
	closeCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	drainErr := b.Close(closeCtx)
	if completionErrors.Load() > 0 {
		return errors.Join(err, drainErr, errors.New("router accounting completion errors"))
	}
	return errors.Join(err, drainErr)
}
