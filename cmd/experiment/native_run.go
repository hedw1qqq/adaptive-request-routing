package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"io"
	"os"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func nativeRunCommand(parent context.Context, args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment run-native", flag.ContinueOnError)
	f.SetOutput(output)
	resolution := f.String("resolution", "", "file emitted by resolve; explicit load/config/phases")
	targetsPath := f.String("admin-targets", "", "strict JSON array of id/origin for caller-owned replicas")
	directory := f.String("output", "", "new artifact directory; parent exists")
	binary := f.String("k6", "", "native pinned k6 executable")
	monotonicBinary := f.String("monotonic-k6", "", "explicit SDK executable with completed descriptor; exclusive with --k6")
	script := f.String("script", "", "workload script; mode-specific default")
	purpose := f.String("purpose", "", "functional only; not a confirmatory execution")
	timeout := f.Duration("timeout", 10*time.Minute, "overall execution deadline (0,15min]")
	adminTimeout := f.Duration("admin-timeout", time.Second, "single admin IO deadline (0,5s]")
	budget := f.Int64("artifact-budget-bytes", 64<<20, "total byte budget including receipt reserve")
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 || *resolution == "" || *targetsPath == "" || *directory == "" || (*binary == "" && *monotonicBinary == "") || (*binary != "" && *monotonicBinary != "") || *purpose != "functional" || *timeout <= 0 || *timeout > 15*time.Minute || *adminTimeout <= 0 || *adminTimeout > 5*time.Second || *budget < 64<<10 || *budget > 1<<40 {
		return errors.New("run-native requires functional purpose, resolution/admin/output/k6 and bounded time/storage")
	}
	var reference *experiment.MonotonicExecutableReference
	if *monotonicBinary != "" {
		value, err := experiment.LoadMonotonicExecutableReference(*monotonicBinary)
		if err != nil {
			return err
		}
		reference = &value
		*binary = value.Path
	}
	if *script == "" {
		if reference != nil {
			*script = "load/monotonic-bound-workload.mjs"
		} else {
			*script = "load/workload.mjs"
		}
	}
	r, err := experiment.LoadResolutionFile(*resolution)
	if err != nil {
		return err
	}
	file, err := os.Open(*targetsPath)
	if err != nil {
		return err
	}
	stat, statErr := file.Stat()
	raw, readErr := io.ReadAll(io.LimitReader(file, experiment.MaxConfigBytes+1))
	closeErr := file.Close()
	if statErr != nil || !stat.Mode().IsRegular() || readErr != nil || closeErr != nil || len(raw) > experiment.MaxConfigBytes || !utf8.Valid(raw) {
		return errors.New("invalid admin targets file")
	}
	var rows []json.RawMessage
	if err := contracts.DecodeStrict(raw, &rows); err != nil {
		return err
	}
	if len(rows) < 1 || len(rows) > 128 {
		return errors.New("invalid admin target count")
	}
	// Decode elements individually: exact struct-key checks do not apply to a
	// slice destination, while encoding/json accepts case-insensitive aliases.
	targets := make([]experiment.AdminTarget, len(rows))
	for i, row := range rows {
		if err := contracts.DecodeStrict(row, &targets[i]); err != nil {
			return err
		}
	}
	ctx, cancel := context.WithTimeout(parent, *timeout)
	defer cancel()
	receipt, runErr := experiment.RunNative(ctx, r, experiment.NativeRunOptions{Directory: *directory, Binary: *binary, Script: *script, Targets: targets, ArtifactBudgetBytes: *budget, AdminTimeout: *adminTimeout, MonotonicReference: reference})
	if receipt.Kind != "" {
		return errors.Join(runErr, json.NewEncoder(output).Encode(receipt))
	}
	return runErr
}
