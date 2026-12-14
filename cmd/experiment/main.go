package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"syscall"

	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := runContext(ctx, os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string, output io.Writer) error {
	return runContext(context.Background(), args, output)
}
func runContext(ctx context.Context, args []string, output io.Writer) error {
	if len(args) != 0 && args[0] == "pause-check" {
		return pauseCheck(ctx, args[1:], output)
	}
	if len(args) != 0 && args[0] == "reproduce-batch" {
		return compilerReplayCommand(args[1:], output)
	}
	if len(args) != 0 && args[0] == "batch-plan" {
		return batchPlanCommand(args[1:], output)
	}
	if len(args) != 0 && args[0] == "run-batch" {
		return batchRunCommand(ctx, args[1:], output)
	}
	if len(args) != 0 && args[0] == "run-compose" {
		return composeRunCommand(ctx, args[1:], output)
	}
	if len(args) != 0 && args[0] == "run-native" {
		return nativeRunCommand(ctx, args[1:], output)
	}
	if len(args) != 0 && args[0] == "--version" {
		return command.VersionOnly("experiment", args, output)
	}
	if len(args) != 0 && (args[0] == "validate" || args[0] == "resolve") {
		return configCommand(args, output)
	}
	if len(args) != 0 && args[0] == "resolve-job" {
		return jobCommand(args, output)
	}
	if len(args) == 0 || args[0] != "plan" {
		return errors.New("experiment: use pause-check, validate, resolve, resolve-job, plan, batch-plan, reproduce-batch, run-batch, run-native, run-compose or --version")
	}
	flags := flag.NewFlagSet("experiment plan", flag.ContinueOnError)
	flags.SetOutput(output)
	planFlags := addPlanFlags(flags)
	if err := flags.Parse(args[1:]); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected plan positional arguments")
	}
	options, err := planFlags.options(flags)
	if err != nil {
		return err
	}
	p, err := experiment.BuildPlan(options)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	return encoder.Encode(p)
}

func jobCommand(args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment resolve-job", flag.ContinueOnError)
	f.SetOutput(output)
	planFlags := addPlanFlags(f)
	path := f.String("config", "", "homogeneous common template JSON/YAML; capacity/resources not attested")
	key := f.String("plan-key", "", "canonical key from experiment plan")
	runID := f.String("run-id", "", "new run identity")
	endpoint := f.String("endpoint", "", "generator HTTP /v1/work endpoint")
	if err := f.Parse(args[1:]); err != nil {
		return err
	}
	if *path == "" || *key == "" || f.NArg() != 0 {
		return errors.New("config and plan-key required; no positional arguments")
	}
	options, err := planFlags.options(f)
	if err != nil {
		return err
	}
	c, err := experiment.LoadConfig(*path)
	if err != nil {
		return err
	}
	r, err := experiment.NewJobResolver(options, c)
	if err != nil {
		return err
	}
	resolved, err := r.Resolve(*key, experiment.LoadIdentity{RunID: *runID, Endpoint: *endpoint})
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	return encoder.Encode(resolved)
}

func configCommand(args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment "+args[0], flag.ContinueOnError)
	f.SetOutput(output)
	path := f.String("config", "", "strict JSON or YAML configuration")
	var runID, endpoint *string
	var warmup, drain *int
	if args[0] == "resolve" {
		runID = f.String("run-id", "", "new execution identity")
		endpoint = f.String("endpoint", "", "generator HTTP /v1/work endpoint")
		warmup = f.Int("warmup-seconds", 90, "preliminary warmup duration")
		drain = f.Int("drain-seconds", 5, "graceful stop duration")
	}
	if err := f.Parse(args[1:]); err != nil {
		return err
	}
	if *path == "" || f.NArg() != 0 {
		return errors.New("config path required; no positional arguments")
	}
	c, err := experiment.LoadConfig(*path)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	if args[0] == "validate" {
		return encoder.Encode(struct {
			Kind            string            `json:"kind"`
			ResearchResults bool              `json:"research_results"`
			Config          experiment.Config `json:"config"`
		}{Kind: "protocol2_config_validation", Config: c})
	}
	r, err := experiment.ResolveLoad(c, experiment.ResolveOptions{RunID: *runID, Endpoint: *endpoint, WarmupSeconds: *warmup, DrainSeconds: *drain})
	if err != nil {
		return err
	}
	return encoder.Encode(r)
}
