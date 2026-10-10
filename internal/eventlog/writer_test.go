package eventlog

import (
	"bytes"
	"context"
	"errors"
	"sync"
	"testing"
	"time"
)

func TestWriterFlushAndClosedSubmit(t *testing.T) {
	var output bytes.Buffer
	w, err := New[int](&output, 8)
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 5; i++ {
		if !w.Submit(i) {
			t.Fatal("unexpected loss")
		}
	}
	if err := w.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if output.String() != "0\n1\n2\n3\n4\n" {
		t.Fatal(output.String())
	}
	if w.Submit(9) || w.Dropped() != 1 {
		t.Fatal("closed submit")
	}
}

type blockedWriter struct {
	started chan struct{}
	release chan struct{}
	once    sync.Once
}

func (w *blockedWriter) Write(p []byte) (int, error) {
	w.once.Do(func() { close(w.started) })
	<-w.release
	return 0, errors.New("synthetic writer failure")
}
func TestOverflowAndWriteFailure(t *testing.T) {
	output := &blockedWriter{started: make(chan struct{}), release: make(chan struct{})}
	w, err := New[int](output, 1)
	if err != nil {
		t.Fatal(err)
	}
	if !w.Submit(1) {
		t.Fatal("initial submit")
	}
	<-output.started
	if !w.Submit(2) || w.Submit(3) || w.Dropped() != 1 {
		t.Fatal("capacity/loss accounting")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Millisecond)
	defer cancel()
	if err := w.Close(ctx); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatal(err)
	}
	close(output.release)
	if err := w.Close(context.Background()); err == nil || w.WriteErrors() != 2 {
		t.Fatal(err, w.WriteErrors())
	}
}
