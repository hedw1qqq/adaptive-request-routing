package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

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
	if len(args) == 0 || args[0] != "plan" {
		return errors.New("experiment: use plan or --version; execution is not implemented yet")
	}
	flags := flag.NewFlagSet("experiment plan", flag.ContinueOnError)
	flags.SetOutput(output)
	n := flags.Int("primary-blocks", 10, "preregistered primary blocks: 10 or 20")
	warmup := flags.Int("warmup-seconds", 90, "warmup phase budget per workload run")
	drain := flags.Int("drain-seconds", 5, "drain phase budget per workload run")
	cooldown := flags.Int("cooldown-seconds", 30, "cooldown phase budget per workload run")
	seed := flags.Uint64("order-seed", 300000, "separate schedule order seed")
	if err := flags.Parse(args[1:]); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected plan positional arguments")
	}
	p, err := experiment.BuildPlan(experiment.PlanOptions{PrimaryBlocks: *n, WarmupSeconds: *warmup, DrainSeconds: *drain, CooldownSeconds: *cooldown, OrderSeed: *seed})
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	return encoder.Encode(p)
}
