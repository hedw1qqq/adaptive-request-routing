package replica

import "testing"

// Literal vectors are also checked by load/selftest.mjs in the pinned k6 VM.
func TestGeneratorClassVectors(t *testing.T) {
	w := Workload{Distribution: "mixture", Seed: 1001, LongFraction: .05}
	for _, row := range []struct {
		index uint64
		class string
	}{{0, "short"}, {42, "long"}, {80, "long"}, {85, "long"}, {87, "long"}, {100, "short"}, {109, "long"}, {172, "long"}, {187, "long"}, {190, "long"}} {
		if got := w.Class(row.index); got != row.class {
			t.Fatalf("index %d: %s != %s", row.index, got, row.class)
		}
	}
	w.Seed = ^uint64(0)
	if w.Class(0) != "long" || w.Class(9007199254740991) != "short" {
		t.Fatal("uint64 seed/safe integer index vector")
	}
	w.Seed = 0
	if w.Class(40) != "long" {
		t.Fatal("zero seed vector")
	}
}
