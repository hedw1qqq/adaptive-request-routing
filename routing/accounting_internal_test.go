package routing

import (
	"testing"
)

func TestPendingRemovalAndBoundedInternalStorage(t *testing.T) {
	b, err := New(DefaultConfig(RoundRobin), []Replica{{ID: "x", InitiallyAvailable: true}}, Options{})
	if err != nil {
		t.Fatal(err)
	}
	first, _ := b.Pick()
	middle, _ := b.Pick()
	last, _ := b.Pick()
	_, _ = b.Complete(middle, Outcome{Kind: NotSent})
	state := b.replicas[0]
	if state.head.lease != first || state.tail.lease != last || state.head.next != state.tail || state.tail.previous != state.head {
		t.Fatal("middle unlink")
	}
	_, _ = b.Complete(first, Outcome{Kind: NotSent})
	_, _ = b.Complete(last, Outcome{Kind: NotSent})
	for i := 0; i < 10000; i++ {
		lease, _ := b.Pick()
		_, _ = b.Complete(lease, Outcome{Kind: NotSent})
	}
	if state.head != nil || state.tail != nil || state.inflight != 0 || b.inflight != 0 {
		t.Fatal("completed storage retained")
	}
	if middle.node.next != nil || middle.node.previous != nil {
		t.Fatal("retained lease retains pending chain")
	}
}
