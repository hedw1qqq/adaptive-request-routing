package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"

	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func main() {
	if err := run(os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string, output io.Writer) error {
	if len(args) != 0 && args[0] == "--version" {
		return command.VersionOnly("experiment", args, output)
	}
	if len(args) != 0 && (args[0] == "validate" || args[0] == "resolve") {
		return configCommand(args, output)
	}
	if len(args) == 0 || args[0] != "plan" {
		return errors.New("experiment: use validate, resolve, plan or --version; execution is not implemented yet")
	}
	flags := flag.NewFlagSet("experiment plan", flag.ContinueOnError)
	flags.SetOutput(output)
	n := flags.Int("primary-blocks", 10, "budget primary blocks: 10 or 20")
	warmup := flags.Int("warmup-seconds", 90, "warmup phase budget per workload run")
	drain := flags.Int("drain-seconds", 5, "drain phase budget per workload run")
	cooldown := flags.Int("cooldown-seconds", 30, "cooldown phase budget per workload run")
	seed := flags.Uint64("order-seed", 300000, "separate schedule order seed")
	mode := flags.String("mode", "budget", "budget or registered; registered requires --registration")
	registration := flags.String("registration", "", "strict JSON registration file")
	rates := flags.String("e09-rates", "0.8,1,1.2", "budget E09 alphas, three comma-separated increasing values")
	if err := flags.Parse(args[1:]); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected plan positional arguments")
	}
	var options experiment.PlanOptions
	switch experiment.PlanMode(*mode) {
	case experiment.Registered:
		if *registration == "" {
			return errors.New("registered mode requires --registration")
		}
		conflicting := false
		flags.Visit(func(f *flag.Flag) {
			if f.Name != "mode" && f.Name != "registration" {
				conflicting = true
			}
		})
		if conflicting {
			return errors.New("registered parameters come from the file; budget flags are forbidden")
		}
		verified, err := experiment.LoadRegistration(*registration)
		if err != nil {
			return err
		}
		options = verified.Options()
	case experiment.Budget:
		if *registration != "" {
			return errors.New("--registration requires --mode registered")
		}
		parsed := []float64{}
		for _, value := range strings.Split(*rates, ",") {
			rate, err := strconv.ParseFloat(strings.TrimSpace(value), 64)
			if err != nil {
				return fmt.Errorf("invalid E09 rate: %w", err)
			}
			parsed = append(parsed, rate)
		}
		options = experiment.PlanOptions{PrimaryBlocks: *n, WarmupSeconds: *warmup, DrainSeconds: *drain,
			CooldownSeconds: *cooldown, OrderSeed: *seed, E09Rates: parsed, Mode: experiment.Budget}
	default:
		return errors.New("unknown plan mode")
	}
	p, err := experiment.BuildPlan(options)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	return encoder.Encode(p)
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
