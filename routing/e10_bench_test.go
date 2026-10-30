package routing_test

import (
	"context"
	"fmt"
	"runtime"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type e10Result struct {
	completed int
	wait      time.Duration
	err       error
}

type e10Driver interface {
	Pick() (*routing.Lease, error)
	Complete(*routing.Lease, routing.Outcome) (routing.Completion, error)
}

type e10Accountant interface {
	e10Driver
	Snapshot() routing.Snapshot
	Close(context.Context) error
}

func e10Drive(balancer e10Driver, cycles int) (result e10Result) {
	for i := 0; i < cycles; i++ {
		lease, err := balancer.Pick()
		if err != nil {
			result.err = err
			return
		}
		result.wait += lease.Decision().WaitDuration
		receipt, err := balancer.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success})
		if err != nil {
			result.err = err
			return
		}
		if !receipt.Eligible {
			result.err = fmt.Errorf("E10 success feedback unexpectedly ineligible")
			return
		}
		result.completed++
	}
	return
}

// Setup and allocations happen before returning. The caller opens the barrier
// inside its measured region and joins every worker before inspecting results.
func e10Workers(balancer e10Driver, cycles, workers int) (func(), func() []e10Result) {
	start := make(chan struct{})
	results := make([]e10Result, workers)
	var ready, finished sync.WaitGroup
	ready.Add(workers)
	finished.Add(workers)
	for i := range results {
		count := cycles / workers
		if i < cycles%workers {
			count++
		}
		go func(index, count int) {
			defer finished.Done()
			ready.Done()
			<-start
			results[index] = e10Drive(balancer, count)
		}(i, count)
	}
	ready.Wait()
	return func() { close(start) }, func() []e10Result { finished.Wait(); return results }
}

func e10Balancer(policy routing.PolicyID, n int) (*routing.Balancer, error) {
	replicas := make([]routing.Replica, n)
	for i := range replicas {
		replicas[i] = routing.Replica{ID: routing.ReplicaID(fmt.Sprint(i)), InitiallyAvailable: true}
	}
	return routing.New(routing.DefaultConfig(policy), replicas, routing.Options{RoutingSeed: 1001})
}

func e10Measure(b *testing.B, balancer e10Accountant, workers int) {
	defer func() {
		if err := balancer.Close(context.Background()); err != nil {
			b.Fatal(err)
		}
	}()
	start, collect := e10Workers(balancer, b.N, workers)
	before, cpuSupported, cpuErr := e10CPUTime()
	if cpuErr != nil {
		// Workers must be released and joined even on setup failure.
		_ = balancer.Close(context.Background())
		start()
		collect()
		b.Fatal(cpuErr)
	}
	b.ReportAllocs()
	b.ResetTimer()
	start()
	results := collect()
	b.StopTimer()
	after, supportedAfter, cpuErr := e10CPUTime()
	if cpuErr != nil || supportedAfter != cpuSupported || after < before {
		b.Fatalf("E10 CPU counter failed: %v", cpuErr)
	}
	completed := 0
	var wait time.Duration
	for _, result := range results {
		if result.err != nil {
			b.Fatal(result.err)
		}
		completed += result.completed
		wait += result.wait
	}
	if completed != b.N || balancer.Snapshot().Inflight != 0 {
		b.Fatal("E10 incomplete cycles or leaked reservations")
	}
	b.ReportMetric(float64(wait)/float64(b.N), "pick-wait-ns/op")
	if cpuSupported {
		b.ReportMetric(float64(after-before)/float64(b.N), "cpu-ns/op")
	}
}

// BenchmarkE10Cycle is opt-in. One op is public Pick + attempted-success
// Complete with zero simulated service, including common accounting/diagnostics.
// It is not an HTTP capacity or service-latency measurement.
func BenchmarkE10Cycle(b *testing.B) {
	for _, policy := range []routing.PolicyID{routing.P2CLIF, routing.P2CPeakEWMA, routing.P2CDAE} {
		for _, n := range []int{4, 32, 128} {
			for _, workers := range []int{1, 64} {
				b.Run(fmt.Sprintf("%s/N%d/C%d", policy, n, workers), func(b *testing.B) {
					balancer, err := e10Balancer(policy, n)
					if err != nil {
						b.Fatal(err)
					}
					e10Measure(b, balancer, workers)
				})
			}
		}
	}
}

func TestE10WorkersFullCycleAndExactPartition(t *testing.T) {
	for _, policy := range []routing.PolicyID{routing.P2CLIF, routing.P2CPeakEWMA, routing.P2CDAE} {
		for _, n := range []int{4, 32, 128} {
			for _, workers := range []int{1, 64} {
				balancer, err := e10Balancer(policy, n)
				if err != nil {
					t.Fatal(err)
				}
				for _, cycles := range []int{1, 131} {
					start, collect := e10Workers(balancer, cycles, workers)
					start()
					results := collect()
					if len(results) != workers {
						t.Fatal("wrong worker count")
					}
					total, low, high := 0, cycles/workers, (cycles+workers-1)/workers
					for _, result := range results {
						if result.err != nil || result.completed < low || result.completed > high || result.wait < 0 {
							t.Fatalf("invalid worker result: %+v", result)
						}
						total += result.completed
					}
					if total != cycles || balancer.Snapshot().Inflight != 0 {
						t.Fatal("lost or leaked cycle")
					}
				}
				if err := balancer.Close(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
		}
	}
}

func TestE10WorkersJoinOnPickFailure(t *testing.T) {
	balancer, err := e10Balancer(routing.P2CDAE, 4)
	if err != nil {
		t.Fatal(err)
	}
	if err := balancer.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	start, collect := e10Workers(balancer, 131, 64)
	start()
	for _, result := range collect() {
		if result.err != routing.ErrClosed || result.completed != 0 {
			t.Fatalf("failed worker did not terminate: %+v", result)
		}
	}
}

func TestE10CPUCounterAvailabilityAndMonotonicity(t *testing.T) {
	before, supported, err := e10CPUTime()
	if err != nil || supported != (runtime.GOOS == "linux") || before < 0 {
		t.Fatal("invalid CPU counter", before, supported, err)
	}
	after, supportedAfter, err := e10CPUTime()
	if err != nil || supportedAfter != supported || after < before {
		t.Fatal("CPU counter regressed", after, supportedAfter, err)
	}
}
