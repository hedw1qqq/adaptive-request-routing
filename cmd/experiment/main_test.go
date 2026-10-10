package main

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func TestPlanCLIRegisteredCounts(t *testing.T) {
	for _, n := range []string{"10", "20"} {
		var out bytes.Buffer
		if err := run([]string{"plan", "--primary-blocks", n}, &out); err != nil {
			t.Fatal(err)
		}
		var p experiment.Plan
		if err := json.Unmarshal(out.Bytes(), &p); err != nil {
			t.Fatal(err)
		}
		want := 468
		if n == "20" {
			want = 738
		}
		if p.WorkloadRuns != want || p.Kind != "protocol2_budget_plan" || len(p.Jobs) != want || p.OrderSeed != 300000 {
			t.Fatal(p.WorkloadRuns, p.Kind, p.OrderSeed)
		}
	}
}

func TestPlanCLIRejectsUnregisteredOrUnimplementedExecution(t *testing.T) {
	for _, args := range [][]string{nil, {"run"}, {"plan", "--primary-blocks", "5"}, {"plan", "--warmup-seconds", "-1"}, {"plan", "extra"}, {"plan", "--unknown"}} {
		if err := run(args, &bytes.Buffer{}); err == nil {
			t.Fatal("invalid CLI accepted", args)
		}
	}
	var out bytes.Buffer
	if err := run([]string{"--version"}, &out); err != nil || !strings.Contains(out.String(), "protocol=2 schema=1") {
		t.Fatal(out.String(), err)
	}
}
