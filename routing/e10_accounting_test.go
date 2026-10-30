package routing_test

import (
	"context"
	"errors"
	"fmt"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func e10AccountingBalancer(kind string, n int) (e10Accountant, error) {
	if kind == "full" {
		return e10Balancer(routing.P2CLIF, n)
	}
	if kind != "lean" {
		return nil, fmt.Errorf("unknown E10 accounting control %q", kind)
	}
	replicas := make([]routing.Replica, n)
	for i := range replicas {
		replicas[i] = routing.Replica{ID: routing.ReplicaID(fmt.Sprint(i)), InitiallyAvailable: true}
	}
	return routing.NewE10LeanAccountingForTest(replicas, routing.Options{RoutingSeed: 1001})
}

// Separate from the G3 benchmark and its raw parser. These test-only control
// rows must not be relabelled as policy samples or H5 observations.
func BenchmarkE10Accounting(b *testing.B) {
	for _, kind := range []string{"full", "lean"} {
		for _, n := range []int{4, 32, 128} {
			for _, workers := range []int{1, 64} {
				b.Run(fmt.Sprintf("%s/N%d/C%d", kind, n, workers), func(b *testing.B) {
					balancer, err := e10AccountingBalancer(kind, n)
					if err != nil {
						b.Fatal(err)
					}
					e10Measure(b, balancer, workers)
				})
			}
		}
	}
}

func TestE10AccountingSelectionParityWithOverlappingLeases(t *testing.T) {
	for _, n := range []int{4, 32, 128} {
		full, err := e10AccountingBalancer("full", n)
		if err != nil {
			t.Fatal(err)
		}
		lean, err := e10AccountingBalancer("lean", n)
		if err != nil {
			t.Fatal(err)
		}
		for round := 0; round < 3; round++ {
			var a, c []*routing.Lease
			for i := 0; i < 131; i++ {
				left, err := full.Pick()
				if err != nil {
					t.Fatal(err)
				}
				right, err := lean.Pick()
				if err != nil {
					t.Fatal(err)
				}
				x, y := left.Decision(), right.Decision()
				if left.ReplicaID() != right.ReplicaID() || x.Sequence != y.Sequence || x.InflightBefore != y.InflightBefore || x.Epoch != y.Epoch || y.OldestAge != 0 {
					t.Fatalf("N%d selection diverged at %d/%d", n, round, i)
				}
				a, c = append(a, left), append(c, right)
			}
			for _, pair := range []struct {
				b      e10Accountant
				leases []*routing.Lease
			}{{full, a}, {lean, c}} {
				// Permutation exercises arbitrary removal, not just FIFO/LIFO.
				for i := 0; i < len(pair.leases); i++ {
					lease := pair.leases[(i*37)%len(pair.leases)]
					receipt, err := pair.b.Complete(lease, routing.Outcome{Attempted: true, Kind: routing.Success})
					if err != nil || !receipt.Eligible {
						t.Fatal("failed success completion", receipt, err)
					}
				}
				if pair.b.Snapshot().Inflight != 0 {
					t.Fatal("leaked total reservations")
				}
				for _, replica := range pair.b.Snapshot().Replicas {
					if replica.Inflight != 0 || replica.OldestAge != 0 {
						t.Fatal("leaked per-replica reservation", replica)
					}
				}
			}
		}
		for _, b := range []e10Accountant{full, lean} {
			if err := b.Close(context.Background()); err != nil {
				t.Fatal(err)
			}
		}
	}
}

func TestE10AccountingWorkersAndTokenLifecycle(t *testing.T) {
	for _, kind := range []string{"full", "lean"} {
		for _, n := range []int{4, 32, 128} {
			for _, workers := range []int{1, 64} {
				b, err := e10AccountingBalancer(kind, n)
				if err != nil {
					t.Fatal(err)
				}
				start, collect := e10Workers(b, 131, workers)
				start()
				total := 0
				for _, row := range collect() {
					if row.err != nil || row.wait < 0 || row.completed < 131/workers || row.completed > (131+workers-1)/workers {
						t.Fatal("invalid worker accounting", row)
					}
					total += row.completed
				}
				if total != 131 || b.Snapshot().Inflight != 0 {
					t.Fatal("incomplete or leaked worker cycles")
				}
				lease, err := b.Pick()
				if err != nil {
					t.Fatal(err)
				}
				success := routing.Outcome{Attempted: true, Kind: routing.Success}
				if _, err := b.Complete(nil, success); err != routing.ErrForeignLease {
					t.Fatal("nil token accepted", err)
				}
				other, err := e10AccountingBalancer(kind, n)
				if err != nil {
					t.Fatal(err)
				}
				if _, err := other.Complete(lease, success); err != routing.ErrForeignLease {
					t.Fatal("foreign token accepted", err)
				}
				if err := other.Close(context.Background()); err != nil {
					t.Fatal(err)
				}
				if _, err := b.Complete(lease, routing.Outcome{Attempted: false, Kind: routing.Success}); err != routing.ErrInvalidOutcome || b.Snapshot().Inflight != 1 {
					t.Fatal("invalid outcome consumed token", err)
				}
				ctx, cancel := context.WithCancel(context.Background())
				cancel()
				if err := b.Close(ctx); !errors.Is(err, context.Canceled) {
					t.Fatal("close did not retain obligation", err)
				}
				if _, err := b.Pick(); err != routing.ErrClosed {
					t.Fatal("pick after close accepted", err)
				}
				if _, err := b.Complete(lease, success); err != nil {
					t.Fatal("completion after close failed", err)
				}
				if _, err := b.Complete(lease, success); err != routing.ErrAlreadyCompleted {
					t.Fatal("duplicate completion accepted", err)
				}
				if b.Snapshot().Inflight != 0 {
					t.Fatal("obligation not released")
				}
				if err := b.Close(context.Background()); err != nil {
					t.Fatal(err)
				}
				start, collect = e10Workers(b, 131, workers)
				start()
				for _, row := range collect() {
					if row.err != routing.ErrClosed || row.completed != 0 {
						t.Fatal("failed workers not joined", row)
					}
				}
			}
		}
	}
}
