package experiment

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestComposeResolutionFileRetainsProcessEvents(t *testing.T) {
	c, _ := deploymentFixture(t)
	c.Events = []ConfigEvent{{OffsetS: 0, EventID: "owned-stop", Type: "stop", ReplicaIDs: []string{"replica-4"}}}
	r, err := ResolveLoad(c, ResolveOptions{RunID: "compose_load", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "resolution.json")
	raw, _ := json.Marshal(r)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	got, err := LoadComposeResolutionFile(path)
	if err != nil || len(got.Config.Events) != 1 || got.Config.Events[0].Type != "stop" {
		t.Fatal(got, err)
	}
	if _, err := LoadResolutionFile(path); err == nil {
		t.Fatal("native unexpectedly accepts process events")
	}
	r.MeasurementEndOffsetMS++
	raw, _ = json.Marshal(r)
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadComposeResolutionFile(path); err == nil {
		t.Fatal("inconsistent resolution accepted")
	}
}
