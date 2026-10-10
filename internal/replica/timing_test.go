package replica

import (
	"context"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// A completed service must not include time spent waiting for the accounting
// mutex. In particular, terminal JSONL service_duration_ns is physical work
// duration rather than administrative lock contention.
func TestServiceDurationExcludesCompletionLockContention(t *testing.T) {
	started := make(chan struct{})
	releaseExecution := make(chan struct{})
	executionReturned := make(chan struct{})
	p, err := New(config(), Options{Execute: func(ctx context.Context, r contracts.WorkRequest, multiplier float64) (string, error) {
		close(started)
		<-releaseExecution
		close(executionReturned)
		return "ok", nil
	}})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close(context.Background()) }()
	done := make(chan Result, 1)
	go func() { result, _ := p.Do(context.Background(), request(0)); done <- result }()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("worker not started")
	}

	p.mu.Lock()
	close(releaseExecution)
	<-executionReturned
	// We deliberately hold the lock after service completion. The recorded
	// service end must precede unlock, independently of worker scheduling.
	time.Sleep(30 * time.Millisecond)
	unlockedAt := time.Now()
	p.mu.Unlock()
	select {
	case result := <-done:
		if !result.EndAt.Before(unlockedAt) {
			t.Fatalf("service timestamp includes lock contention: end=%v unlock=%v", result.EndAt, unlockedAt)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("job did not finish")
	}
}

// Admission starts inside the pool critical section, not when an HTTP handler
// begins validating or waits on the lock.
func TestAdmissionTimestampExcludesEntryLockContention(t *testing.T) {
	p, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close(context.Background()) }()
	p.mu.Lock()
	started := make(chan struct{})
	done := make(chan Result, 1)
	go func() {
		close(started)
		result, _ := p.Do(context.Background(), request(0))
		done <- result
	}()
	<-started
	time.Sleep(30 * time.Millisecond)
	unlockedAt := time.Now()
	p.mu.Unlock()
	select {
	case result := <-done:
		if result.AdmitAt.Before(unlockedAt) {
			t.Fatalf("admission timestamp includes lock contention: admit=%v unlock=%v", result.AdmitAt, unlockedAt)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("job did not finish")
	}
}
