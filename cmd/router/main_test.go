package main

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestVersionAndInvalidRouterFlags(t *testing.T) {
	var output, logs bytes.Buffer
	if err := run(context.Background(), []string{"--version"}, &output, &logs); err != nil || !strings.Contains(output.String(), "router") {
		t.Fatal(output.String(), logs.String(), err)
	}
	for _, args := range [][]string{{"--replica", "bad"}, {"--replica", "a=http://user:secret@localhost:8081"}, {"--policy", "unknown"}, {"--variant", "no_age"}, {"--deadline", "0s"}, {"--listen", "bad address"}, {"--unexpected"}, {"positional"}} {
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		if err := run(ctx, args, &output, &logs); err == nil {
			t.Fatal("invalid flags accepted", args)
		}
	}
}
func TestRouterCanceledStartupDrains(t *testing.T) {
	var output, logs bytes.Buffer
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--replica", "a=http://127.0.0.1:1", "--replica-admin", "a=http://127.0.0.1:2"}, &output, &logs); err != nil {
		t.Fatal(err)
	}
	if output.Len() != 0 {
		t.Fatal("unstructured stdout")
	}
}

func TestRandomPolicyCLIUsesPublicIdentifier(t *testing.T) {
	var output, logs bytes.Buffer
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--policy", "random"}, &output, &logs); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(logs.String(), "policy=random") {
		t.Fatal(logs.String())
	}
}

func TestLatencyPolicyCLIUsesPublicIdentifier(t *testing.T) {
	for _, policy := range []string{"p2c_ewma", "p2c_peak_ewma"} {
		var output, logs bytes.Buffer
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--policy", policy}, &output, &logs); err != nil {
			t.Fatal(err)
		}
		if !strings.Contains(logs.String(), "policy="+policy) {
			t.Fatal(logs.String())
		}
	}
}

func TestRegisteredVariantsCLI(t *testing.T) {
	cases := []struct{ policy, variant string }{
		{"p2c_dae", "default"}, {"p2c_dae", "no_age"}, {"p2c_dae", "single"}, {"p2c_dae", "no_explore"},
		{"p2c_peak_ewma", "with_age"}, {"p2c_peak_ewma", "no_explore"},
	}
	for _, test := range cases {
		var output, logs bytes.Buffer
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--policy", test.policy, "--variant", test.variant}, &output, &logs); err != nil {
			t.Fatal(test, err)
		}
	}
}

func TestTraceFileIsExclusiveAndObservationFlagsAreValidated(t *testing.T) {
	var output, logs bytes.Buffer
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	for _, args := range [][]string{{"--trace-rate", "NaN"}, {"--trace-rate", "2"}, {"--raw-buffer", "0"}, {"--raw-buffer", "1048577"}} {
		if err := run(ctx, args, &output, &logs); err == nil {
			t.Fatal("invalid observation flags accepted", args)
		}
	}
	path := filepath.Join(t.TempDir(), "protected.jsonl")
	if err := os.WriteFile(path, []byte("existing"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--trace-file", path}, &output, &logs); err == nil {
		t.Fatal("trace file overwritten")
	}
	data, err := os.ReadFile(path)
	if err != nil || string(data) != "existing" {
		t.Fatal(string(data), err)
	}
}
