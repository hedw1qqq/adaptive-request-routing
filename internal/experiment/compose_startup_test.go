package experiment

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestComposeStartupEvidence(t *testing.T) {
	c, _ := deploymentFixture(t)
	for _, service := range []string{"router", "replica-4"} {
		var startup any
		var id any
		gomax := c.Resources.Router.GOMAXPROCS
		role := "router"
		if service == "router" {
			startup, _ = c.RouterStartup("startup_run")
		} else {
			startup, _ = c.ReplicaStartup("startup_run", service)
			id, role, gomax = service, "replica", c.Resources.Replica.GOMAXPROCS
		}
		row := map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "service_configuration", "role": role, "run_id": "startup_run", "replica_id": id, "gomaxprocs": gomax, "startup": startup}
		b, _ := json.Marshal(row)
		line := "ARR_SERVICE_CONFIG " + string(b)
		if _, err := composeStartupEvidence("diagnostic noise\n"+line+"\nready\n", c, "startup_run", service); err != nil {
			t.Fatal(service, err)
		}
		for name, logs := range map[string]string{
			"missing": "ready\n", "repeated": line + "\n" + line,
			"duplicate_key": strings.Replace(line, `"schema_version":1`, `"schema_version":1,"schema_version":1`, 1),
			"wrong_run":     strings.Replace(line, "startup_run", "other_run", 1),
			"extra_field":   strings.Replace(line, `{"`, `{"unknown":1,"`, 1),
			"wrong_startup": strings.Replace(line, `"startup":{`, `"startup":{"unknown":1,`, 1),
		} {
			t.Run(service+"/"+name, func(t *testing.T) {
				if _, err := composeStartupEvidence(logs, c, "startup_run", service); err == nil {
					t.Fatal("invalid startup evidence accepted")
				}
			})
		}
	}
}
