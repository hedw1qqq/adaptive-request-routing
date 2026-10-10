package health

import (
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestProberRejectsAliasedEndpoints(t *testing.T) {
	if p, err := NewHTTPProber(map[routing.ReplicaID]string{"a": "http://localhost:9081", "b": "http://localhost:9081/"}, time.Second); err == nil {
		p.Close()
		t.Fatal("two IDs share an admin endpoint")
	}
}
