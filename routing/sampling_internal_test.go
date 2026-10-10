package routing

import (
	"context"
	"testing"
)

func TestPairSamplingIsDistinctAndFixedSeedCoversOrderedPairs(t *testing.T) {
	b, err := New(DefaultConfig(P2CLIF), []Replica{{ID: "a", InitiallyAvailable: true}, {ID: "b", InitiallyAvailable: true}, {ID: "c", InitiallyAvailable: true}, {ID: "d", InitiallyAvailable: true}}, Options{RoutingSeed: 42})
	if err != nil {
		t.Fatal(err)
	}
	defer b.Close(context.Background())
	counts := make(map[[2]ReplicaID]int)
	for i := 0; i < 12000; i++ {
		a, c := b.pairLocked()
		if a == c || !a.available || !c.available {
			t.Fatal("invalid candidate pair")
		}
		counts[[2]ReplicaID{a.id, c.id}]++
	}
	if len(counts) != 12 {
		t.Fatal("missing ordered pairs", counts)
	}
	for pair, count := range counts {
		if count < 800 || count > 1200 {
			t.Fatal("fixed-seed pair distribution regression", pair, count)
		}
	}
}
