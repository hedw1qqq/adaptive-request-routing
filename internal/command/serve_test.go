package command

import (
	"context"
	"io"
	"net/http"
	"testing"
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
