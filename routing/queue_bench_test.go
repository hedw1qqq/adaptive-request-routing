package routing_test

import (
	"context"
	"fmt"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func BenchmarkQueuePolicies(b *testing.B) {
	for _, policy := range []routing.PolicyID{routing.LeastInflight, routing.P2CLIF} {
		for _, size := range []int{2, 16, 256, 4096} {
			b.Run(fmt.Sprintf("%s/N%d", policy, size), func(b *testing.B) {
				replicas := make([]routing.Replica, size)
				for i := range replicas {
					replicas[i] = routing.Replica{ID: routing.ReplicaID(fmt.Sprint(i)), InitiallyAvailable: true}
				}
				balancer, err := routing.New(routing.DefaultConfig(policy), replicas, routing.Options{Clock: &fakeClock{}, RoutingSeed: 42})
				if err != nil {
					b.Fatal(err)
				}
				defer balancer.Close(context.Background())
				b.ReportAllocs()
				b.ResetTimer()
				for i := 0; i < b.N; i++ {
					l, err := balancer.Pick()
					if err != nil {
						b.Fatal(err)
					}
					if _, err := balancer.Complete(l, routing.Outcome{Kind: routing.NotSent}); err != nil {
						b.Fatal(err)
					}
				}
			})
		}
	}
}
