package consumer_test

import (
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"testing"
)

func TestPublicConfig(t *testing.T) {
	config := routing.DefaultConfig(routing.RoundRobin)
	if err := config.Validate(); err != nil {
		t.Fatal(err)
	}
}
