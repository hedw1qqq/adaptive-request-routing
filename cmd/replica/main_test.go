package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net"
	"strings"
	"testing"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

func TestCanceledRunWritesJoinedLifecycle(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	var output, logs bytes.Buffer
	if err := run(ctx, []string{"--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--run-id", "synthetic_test_fixture"}, &output, &logs); err != nil {
		t.Fatal(err, logs.String())
	}
	lines := strings.Split(strings.TrimSpace(output.String()), "\n")
	if len(lines) != 2 {
		t.Fatal("wrong lifecycle output", output.String())
	}
	var begin, end replica.Lifecycle
	if json.Unmarshal([]byte(lines[0]), &begin) != nil || json.Unmarshal([]byte(lines[1]), &end) != nil || begin.Phase != "boot" || end.Phase != "shutdown" || begin.BootID != end.BootID || begin.OriginUTC != end.OriginUTC || end.TerminalCount != 0 || end.Dropped != 0 || end.WriteErrors != 0 {
		t.Fatal(begin, end)
	}
}

type failStartup struct{}

var errStartup = errors.New("synthetic startup write failure")

func (failStartup) Write([]byte) (int, error) { return 0, errStartup }

func TestStartupFailureDoesNotListen(t *testing.T) {
	var logs bytes.Buffer
	err := run(context.Background(), nil, failStartup{}, &logs)
	if !errors.Is(err, errStartup) || strings.Contains(logs.String(), "listening") {
		t.Fatal("served after failed boot output", err, logs.String())
	}
}

func TestListenerFailureDoesNotCertifyShutdown(t *testing.T) {
	occupied, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer occupied.Close()
	var output, logs bytes.Buffer
	err = run(context.Background(), []string{"--listen", occupied.Addr().String(), "--admin-listen", "127.0.0.1:0"}, &output, &logs)
	if err == nil {
		t.Fatal("accepted occupied data listener")
	}
	lines := strings.Split(strings.TrimSpace(output.String()), "\n")
	if len(lines) != 1 || strings.Contains(output.String(), `"phase":"shutdown"`) {
		t.Fatal("failed serve certified lifecycle closure", output.String())
	}
}
