package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

type batchStrings []string

func (s *batchStrings) String() string { return strings.Join(*s, ",") }
func (s *batchStrings) Set(value string) error {
	if value == "" {
		return errors.New("empty batch selection/input")
	}
	*s = append(*s, value)
	return nil
}

type batchCLIFlags struct {
	plan               planFlagValues
	delay, cpu, limits *string
	fixtureCooldown    *int
	selected, fixtures batchStrings
}

func addBatchFlags(f *flag.FlagSet) *batchCLIFlags {
	p := &batchCLIFlags{plan: addPlanFlags(f), delay: f.String("delay-config", "", "common canonical delay template"), cpu: f.String("cpu-config", "", "common canonical CPU template"), limits: f.String("limits", "", "strict JSON BatchLimits"), fixtureCooldown: f.Int("fixture-cooldown-seconds", 0, "functional fixtures only")}
	f.Var(&p.selected, "select", "whole canonical CellKey:Block; repeat for multiple groups")
	f.Var(&p.fixtures, "fixture-resolution", "strict short functional resolution file; repeat in order")
	return p
}

type preparedCLIBatch struct {
	schedule experiment.BatchSchedule
	configs  []experiment.Config
	run      func(context.Context, experiment.BatchRuntimeOptions) (experiment.BatchReceipt, error)
}

func (b preparedCLIBatch) validateDeployment(o experiment.ComposeDeploymentOptions) error {
	if len(b.configs) == 0 {
		return experiment.ErrBatchPlan
	}
	for index, c := range b.configs {
		if err := experiment.ValidateComposeArtifactBudget(b.schedule.Limits.PerRunArtifactBytes, c.Replicas.Count); err != nil {
			return fmt.Errorf("job %d artifact budget: %w", index, err)
		}
		n := c.Replicas.Count
		ports := make([]uint16, n+5)
		for i := range ports {
			ports[i] = uint16(13000 + i)
		}
		o.ReplicaAdminPorts = ports[:n]
		o.RouterPort, o.RouterAdminPort, o.ClockPort, o.PrometheusPort, o.GrafanaPort = ports[n], ports[n+1], ports[n+2], ports[n+3], ports[n+4]
		if _, err := experiment.BuildComposeDeployment(c, "batch_preflight", o); err != nil {
			return fmt.Errorf("job %d deployment: %w", index, err)
		}
	}
	return nil
}

func (p *batchCLIFlags) prepare(f *flag.FlagSet) (preparedCLIBatch, error) {
	var result preparedCLIBatch
	if len(p.fixtures) > 32 || len(p.selected) > 1024 {
		return result, errors.New("too many batch inputs")
	}
	var limits experiment.BatchLimits
	if *p.limits == "" {
		return result, errors.New("--limits required")
	}
	if err := readBatchJSON(*p.limits, &limits); err != nil {
		return result, err
	}
	if len(p.fixtures) > 0 {
		mixed := *p.delay != "" || *p.cpu != "" || len(p.selected) > 0
		f.Visit(func(flag *flag.Flag) {
			switch flag.Name {
			case "primary-blocks", "warmup-seconds", "drain-seconds", "cooldown-seconds", "order-seed", "mode", "registration", "e09-rates":
				mixed = true
			}
		})
		if mixed {
			return result, errors.New("functional resolutions cannot mix with canonical templates/selections/plan flags")
		}
		runs := []experiment.LoadResolution{}
		for _, path := range p.fixtures {
			r, err := experiment.LoadComposeResolutionFile(path)
			if err != nil {
				return result, err
			}
			runs = append(runs, r)
		}
		b, err := experiment.NewFunctionalBatch([][]experiment.LoadResolution{runs}, *p.fixtureCooldown, limits)
		if err != nil {
			return result, err
		}
		configs := make([]experiment.Config, len(runs))
		for i, r := range runs {
			configs[i] = r.Config
		}
		return preparedCLIBatch{schedule: b.Schedule(), configs: configs, run: func(ctx context.Context, o experiment.BatchRuntimeOptions) (experiment.BatchReceipt, error) {
			return experiment.RunFunctionalBatch(ctx, b, o)
		}}, nil
	}
	if len(p.selected) == 0 {
		return result, errors.New("--select or --fixture-resolution required")
	}
	fixtureFlag := false
	f.Visit(func(flag *flag.Flag) {
		if flag.Name == "fixture-cooldown-seconds" {
			fixtureFlag = true
		}
	})
	if fixtureFlag {
		return result, errors.New("fixture cooldown cannot change canonical plan")
	}
	options, err := p.plan.options(f)
	if err != nil {
		return result, err
	}
	templates := map[string]experiment.Config{}
	for profile, path := range map[string]string{"delay": *p.delay, "cpu": *p.cpu} {
		if path != "" {
			c, err := experiment.LoadConfig(path)
			if err != nil {
				return result, err
			}
			templates[profile] = c
		}
	}
	selections := []experiment.BatchSelection{}
	for _, value := range p.selected {
		pos := strings.LastIndex(value, ":")
		if pos <= 0 {
			return result, errors.New("selection must be CellKey:Block")
		}
		block, err := strconv.Atoi(value[pos+1:])
		if err != nil || strconv.Itoa(block) != value[pos+1:] {
			return result, errors.New("selection block must be canonical integer")
		}
		selections = append(selections, experiment.BatchSelection{CellKey: value[:pos], Block: block})
	}
	b, err := experiment.NewPreparedBatch(options, templates, selections, limits)
	if err != nil {
		return result, err
	}
	schedule := b.Schedule()
	configs := make([]experiment.Config, 0, schedule.Runs)
	for bi, block := range schedule.Blocks {
		for ji := range block.Jobs {
			resolved, err := b.Resolve(bi, ji, "batch_preflight")
			if err != nil {
				return result, err
			}
			configs = append(configs, resolved.Config)
		}
	}
	return preparedCLIBatch{schedule: schedule, configs: configs, run: func(ctx context.Context, o experiment.BatchRuntimeOptions) (experiment.BatchReceipt, error) {
		return experiment.RunPreparedBatch(ctx, b, o)
	}}, nil
}

// readBatchJSON is bounded and rejects unknown/duplicate/aliased JSON keys.
func readBatchJSON(path string, value any) error {
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	if !info.Mode().IsRegular() {
		return errors.New("batch input must be a regular JSON file")
	}
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	stat, statErr := f.Stat()
	if statErr != nil || !stat.Mode().IsRegular() {
		return errors.Join(errors.New("invalid batch input"), statErr, f.Close())
	}
	raw, readErr := io.ReadAll(io.LimitReader(f, experiment.MaxConfigBytes+1))
	closeErr := f.Close()
	if readErr != nil || closeErr != nil || len(raw) > experiment.MaxConfigBytes || !utf8.Valid(raw) {
		return errors.Join(errors.New("invalid bounded batch input"), readErr, closeErr)
	}
	return contracts.DecodeStrict(raw, value)
}

func batchPlanCommand(args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment batch-plan", flag.ContinueOnError)
	f.SetOutput(output)
	flags := addBatchFlags(f)
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 {
		return errors.New("unexpected batch positional arguments")
	}
	b, err := flags.prepare(f)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(output)
	encoder.SetIndent("", "  ")
	return encoder.Encode(b.schedule)
}

func batchRunCommand(parent context.Context, args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment run-batch", flag.ContinueOnError)
	f.SetOutput(output)
	flags := addBatchFlags(f)
	expected := f.String("expected-schedule", "", "saved output of batch-plan with matching inputs")
	directory := f.String("output", "", "new private batch directory; parent exists")
	id := f.String("batch-id", "", "explicit batch identity")
	purpose := f.String("purpose", "", "functional only; scientific gates separate")
	timeout := f.Duration("timeout", 30*time.Minute, "overall functional bound (0,2h], covering conservative schedule")
	source := f.String("source-root", ".", "checkout with load and pinned image lock")
	contextName := f.String("context", "", "explicit local Docker context")
	image := f.String("app-image", "", "already inspected sha256 image ID; no source proof implied")
	monotonicK6 := f.String("monotonic-k6", "", "explicit custom SDK executable; stock mode when omitted")
	auxCPU := f.String("aux-cpus", "", "explicit auxiliary CPU set")
	auxMemory := f.Int("aux-memory-mb", 512, "auxiliary memory MiB")
	auxGOMAX := f.Int("aux-gomaxprocs", 1, "auxiliary GOMAXPROCS request")
	uid, gid := 65532, 65532
	if os.Getuid() > 0 && os.Getgid() > 0 {
		uid, gid = os.Getuid(), os.Getgid()
	}
	appUID, appGID := f.Int("uid", uid, "nonroot application UID"), f.Int("gid", gid, "nonroot application GID")
	admin := f.Duration("admin-timeout", time.Second, "admin request bound (0,5s]")
	docker := f.Duration("docker-timeout", 5*time.Second, "Docker metadata command bound (0,5s]")
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 || *expected == "" || *directory == "" || *id == "" || *purpose != "functional" || *contextName == "" || *image == "" || *auxCPU == "" || *timeout <= 0 || *timeout > 2*time.Hour || *admin <= 0 || *admin > 5*time.Second || *docker <= 0 || *docker > 5*time.Second {
		return errors.New("run-batch requires expected-schedule/output/batch-id/functional purpose/context/app-image/aux-cpus and bounded deadlines")
	}
	if err := parent.Err(); err != nil {
		return err
	}
	b, err := flags.prepare(f)
	if err != nil {
		return err
	}
	if b.schedule.WorstWallMS > timeout.Milliseconds() {
		return errors.New("overall timeout cannot cover conservative batch envelope")
	}
	var wanted experiment.BatchSchedule
	if err := readBatchJSON(*expected, &wanted); err != nil {
		return err
	}
	x, _ := json.Marshal(wanted)
	y, _ := json.Marshal(b.schedule)
	if !bytes.Equal(x, y) {
		return errors.New("rebuilt batch differs from expected frozen schedule")
	}
	root, err := filepath.Abs(*source)
	if err != nil {
		return err
	}
	dir, err := filepath.Abs(*directory)
	if err != nil {
		return err
	}
	images, err := loadComposeImages(filepath.Join(root, "infra", "images.lock.json"))
	if err != nil {
		return err
	}
	o := experiment.ComposeBatchOptions{SourceRoot: root, AppImage: *image, Context: *contextName, Images: images, AuxiliaryResources: experiment.ResourceConfig{CPUs: *auxCPU, MemoryMB: *auxMemory, GOMAXPROCS: *auxGOMAX}, AppUID: *appUID, AppGID: *appGID, AdminTimeout: *admin, DockerTimeout: *docker}
	if *monotonicK6 != "" {
		reference, err := experiment.LoadMonotonicExecutableReference(*monotonicK6)
		if err != nil {
			return err
		}
		o.MonotonicReference = &reference
	}
	if err := o.Validate(); err != nil {
		return err
	}
	// Pure validation using placeholder ports; these ports are never bound or
	// persisted. Each actual assignment obtains its own held ephemeral ports.
	err = b.validateDeployment(experiment.ComposeDeploymentOptions{Project: "arr-run-000000000000", Directory: filepath.Join(dir, "runs", "batch_preflight"), SourceRoot: root, AppImage: *image, Images: images, AuxiliaryResources: o.AuxiliaryResources, AppUID: o.AppUID, AppGID: o.AppGID, Lifetime: time.Duration(b.schedule.Limits.RunTimeoutMS) * time.Millisecond, MonotonicReference: o.MonotonicReference})
	if err != nil {
		return fmt.Errorf("batch deployment preflight: %w", err)
	}
	ctx, cancel := context.WithTimeout(parent, *timeout)
	defer cancel()
	receipt, runErr := b.run(ctx, experiment.BatchRuntimeOptions{Directory: dir, BatchID: *id, Purpose: *purpose, Invoke: experiment.ComposeBatchInvoke(o), MonotonicReference: o.MonotonicReference})
	if receipt.Kind != "" {
		return errors.Join(runErr, json.NewEncoder(output).Encode(receipt))
	}
	return runErr
}
