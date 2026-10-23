package main

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func TestClockRelayCLIRejectsInvalidBeforeListen(t *testing.T) {
	for _, args := range [][]string{nil, {"--run-id=test", "--probe-listen=0.0.0.0:9082", "--control-listen=0.0.0.0:9082"}, {"--run-id=test", "--max-duration=0s"}, {"--run-id=test", "--probe-listen=192.0.2.1:9082"}, {"--token=never-echo-this"}} {
		if err := run(context.Background(), args, ""); !errors.Is(err, experiment.ErrClockRelay) {
			t.Fatal(err)
		}
	}
}

func TestClockRelayCLIRejectsUnknownSourceWithValidIdentity(t *testing.T) {
	token := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
	if err := run(context.Background(), []string{"--run-id=cli_fixture", "--clock-source=unknown", "--max-duration=1ms"}, token); !errors.Is(err, experiment.ErrClockRelay) {
		t.Fatal(err)
	}
}

func TestClockRelayCLIServesAndJoinsOnCancel(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	token := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
	relay, err := experiment.NewClockRelay(ctx, "cli_fixture", token)
	if err != nil {
		t.Fatal(err)
	}
	probe, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	control, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		probe.Close()
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- serve(ctx, relay, probe, control) }()
	r, err := http.NewRequestWithContext(ctx, http.MethodGet, "http://"+control.Addr().String()+"/relay/v1/ready", nil)
	if err != nil {
		t.Fatal(err)
	}
	r.Header.Set("Authorization", "Bearer "+token)
	client := &http.Client{Timeout: time.Second}
	defer client.CloseIdleConnections()
	res, err := client.Do(r)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := io.ReadAll(res.Body)
	res.Body.Close()
	if err != nil || res.StatusCode != 200 || len(raw) == 0 {
		t.Fatal(res.StatusCode, string(raw), err)
	}
	cancel()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if _, err = client.Get("http://" + control.Addr().String() + "/relay/v1/ready"); err == nil {
		t.Fatal("control listener survived shutdown")
	}
}
