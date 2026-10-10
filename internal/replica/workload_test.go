package replica

import (
	"context"
	"testing"
	"time"
)

func TestWorkloadDeterministicAndCancelable(t *testing.T) {
	if mix64(0) != 0xe220a8397b1dcdaf {
		t.Fatal("hash algorithm drift")
	}
	w := Workload{Profile: "delay", Distribution: "mixture", Mean: 10 * time.Millisecond, Short: 5 * time.Millisecond, Long: 105 * time.Millisecond, LongFraction: .05, ResponseBytes: 256, Seed: 1001}
	if err := w.Validate(); err != nil {
		t.Fatal(err)
	}
	long := 0
	for i := uint64(0); i < 10000; i++ {
		class := w.Class(i)
		if class == "long" {
			long++
		}
		if class != w.Class(i) {
			t.Fatal("unstable workload")
		}
	}
	if long < 400 || long > 600 {
		t.Fatal("fixed-seed class count", long)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := w.Execute(ctx, 0, 1); err == nil {
		t.Fatal("canceled delay executed")
	}
	w.Profile = "cpu"
	w.CPUIterations = 100
	if err := w.Validate(); err != nil {
		t.Fatal(err)
	}
	a, err := w.Execute(context.Background(), 4, 1)
	if err != nil {
		t.Fatal(err)
	}
	b, err := w.Execute(context.Background(), 4, 1)
	if err != nil || a != b {
		t.Fatal(a, b, err)
	}
	c, err := w.Execute(context.Background(), 4, 2)
	if err != nil || c == a {
		t.Fatal("fixed work multiplier")
	}
	if _, err := w.Execute(ctx, 4, 1); err == nil {
		t.Fatal("canceled CPU executed")
	}
}

func TestCPUFixedCountGolden(t *testing.T) {
	w := config().Workload
	w.Profile, w.CPUIterations, w.Seed = "cpu", 100, 1001
	got, err := w.Execute(context.Background(), 4, 1)
	if err != nil || got != "d3578a09fca91e90" {
		t.Fatalf("100 fixed operations: result=%s err=%v", got, err)
	}
}
