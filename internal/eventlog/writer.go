// Package eventlog writes immutable JSONL records through a bounded queue.
package eventlog

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"sync"
	"sync/atomic"
)

type Writer[T any] struct {
	mu                   sync.Mutex
	queue                chan T
	done                 chan struct{}
	closed               bool
	dropped, writeErrors atomic.Uint64
}

func New[T any](output io.Writer, capacity int) (*Writer[T], error) {
	if output == nil || capacity < 1 {
		return nil, errors.New("invalid event writer")
	}
	w := &Writer[T]{queue: make(chan T, capacity), done: make(chan struct{})}
	go func() {
		defer close(w.done)
		encoder := json.NewEncoder(output)
		for event := range w.queue {
			if err := encoder.Encode(event); err != nil {
				w.writeErrors.Add(1)
			}
		}
	}()
	return w, nil
}

// Submit never waits for disk or queue space. Caller transfers immutable values;
// mutable objects referenced by event must not subsequently be changed.
func (w *Writer[T]) Submit(event T) bool {
	w.mu.Lock()
	defer w.mu.Unlock()
	if !w.closed {
		select {
		case w.queue <- event:
			return true
		default:
		}
	}
	w.dropped.Add(1)
	return false
}
func (w *Writer[T]) Dropped() uint64     { return w.dropped.Load() }
func (w *Writer[T]) WriteErrors() uint64 { return w.writeErrors.Load() }
func (w *Writer[T]) Close(ctx context.Context) error {
	w.mu.Lock()
	if !w.closed {
		w.closed = true
		close(w.queue)
	}
	w.mu.Unlock()
	select {
	case <-w.done:
	case <-ctx.Done():
		return ctx.Err()
	}
	if w.WriteErrors() > 0 || w.Dropped() > 0 {
		return errors.New("event log has lost or unwritten records")
	}
	return nil
}
