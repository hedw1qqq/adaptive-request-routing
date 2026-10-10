package health

import (
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestConcurrentDataAndProbeTransitionsDrain(t *testing.T) {
	m, b, clock := setup(t)
	start := make(chan struct{})
	var wg sync.WaitGroup
	for worker := 0; worker < 16; worker++ {
		wg.Add(1)
		go func(worker int) {
			defer wg.Done()
			<-start
			for j := 0; j < 200; j++ {
				l, err := m.Pick()
				if errors.Is(err, routing.ErrNoHealthy) {
					continue
				}
				if err != nil {
					t.Error(err)
					continue
				}
				kind := routing.Success
				if (worker+j)%7 == 0 {
					kind = routing.TransportError
				}
				if _, err := m.Complete(l, routing.Outcome{Attempted: true, Kind: kind}); err != nil {
					t.Error(err)
				}
			}
		}(worker)
	}
	wg.Add(1)
	go func() {
		defer wg.Done()
		<-start
		for i := 0; i < 200; i++ {
			p, err := m.BeginProbe("a")
			if err != nil {
				t.Error(err)
				return
			}
			clock.advance(2 * time.Second)
			if err := m.FinishProbe(p, i%5 != 0); err != nil {
				t.Error(err)
			}
		}
	}()
	close(start)
	wg.Wait()
	if s := b.Snapshot(); s.Inflight != 0 || s.Replicas[0].Inflight != 0 {
		t.Fatal(s)
	}
	if row(m).ProbePending {
		t.Fatal("probe token leaked")
	}
}

func TestClockFailureStillFreesReservation(t *testing.T) {
	m, b, clock := setup(t)
	l, err := m.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.advance(-time.Second)
	if receipt, err := m.Complete(l, routing.Outcome{Attempted: true, Kind: routing.TransportError}); !errors.Is(err, routing.ErrClock) || receipt.Eligible {
		t.Fatal(receipt, err)
	}
	if b.Snapshot().Inflight != 0 || row(m).PassiveFailures != 0 {
		t.Fatal("clock error affected health/accounting")
	}
}
