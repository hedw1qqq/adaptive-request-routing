package command

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"testing"
	"time"
)

func TestServePairCancellationAndBadAddress(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := ServePair(ctx, "127.0.0.1:0", "127.0.0.1:0", http.NewServeMux(), http.NewServeMux(), io.Discard); err != nil {
		t.Fatal(err)
	}
	if err := ServePair(context.Background(), "invalid", "127.0.0.1:0", http.NewServeMux(), http.NewServeMux(), io.Discard); err == nil {
		t.Fatal("bad address accepted")
	}
}

type serveNotice chan string

func (n serveNotice) Write(b []byte) (int, error) { n <- string(b); return len(b), nil }

func TestServePairConfiguredWriteTimeoutControlsActualResponse(t *testing.T) {
	for _, budget := range []time.Duration{10 * time.Millisecond, 300 * time.Millisecond} {
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		notice := make(serveNotice, 1)
		done := make(chan error, 1)
		h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			time.Sleep(60 * time.Millisecond)
			_, _ = io.WriteString(w, "response")
		})
		go func() {
			done <- ServePairWithTimeout(ctx, "127.0.0.1:0", "127.0.0.1:0", h, http.NewServeMux(), notice, budget)
		}()
		var data, admin string
		select {
		case line := <-notice:
			if _, err := fmt.Sscanf(line, "listening data=%s admin=%s", &data, &admin); err != nil {
				cancel()
				<-done
				t.Fatal(err)
			}
		case <-ctx.Done():
			cancel()
			<-done
			t.Fatal("missing listener")
		}
		client := &http.Client{Timeout: time.Second}
		response, err := client.Get("http://" + data)
		if response != nil {
			_, _ = io.Copy(io.Discard, response.Body)
			_ = response.Body.Close()
		}
		cancel()
		if stopErr := <-done; stopErr != nil {
			t.Fatal(stopErr)
		}
		client.CloseIdleConnections()
		if (budget < 60*time.Millisecond) != (err != nil) {
			t.Fatal("write timeout ignored", budget, err)
		}
	}
}

func TestServePairWithTimeoutValidatesBeforeListening(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	for _, timeout := range []time.Duration{0, -time.Second, 12 * time.Minute} {
		if err := ServePairWithTimeout(ctx, "127.0.0.1:0", "127.0.0.1:0", http.NewServeMux(), http.NewServeMux(), io.Discard, timeout); err == nil {
			t.Fatal("invalid timeout accepted")
		}
	}
	if err := ServePairWithTimeout(ctx, "127.0.0.1:0", "127.0.0.1:0", http.NewServeMux(), http.NewServeMux(), io.Discard, 7*time.Second); err != nil {
		t.Fatal(err)
	}
}
