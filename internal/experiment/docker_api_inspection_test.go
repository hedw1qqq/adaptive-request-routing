package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func apiInspectionFixture(s dockerInspection) map[string]any {
	return map[string]any{"Id": s.ID, "Image": s.ImageID, "RestartCount": s.RestartCount,
		"Config":          map[string]any{"Labels": map[string]any{"com.docker.compose.project": s.Project, "com.docker.compose.service": s.Service, "io.arr.run-id": s.RunID, "io.arr.role": s.Role, "com.docker.compose.oneoff": s.Oneoff}, "Env": []string{"PRIVATE_FIXTURE=do-not-persist-env"}},
		"State":           map[string]any{"Status": s.Status, "Running": s.Running, "Paused": s.Paused, "Restarting": s.Restarting, "StartedAt": s.StartedUTC, "FinishedAt": s.FinishedUTC, "ExitCode": s.ExitCode},
		"HostConfig":      map[string]any{"RestartPolicy": map[string]any{"Name": s.RestartPolicy}},
		"NetworkSettings": map[string]any{"Ports": map[string]any{"9081/tcp": s.AdminBindings}}}
}

func TestAPIInspectionWhitelistAndStrictTypes(t *testing.T) {
	opts, fake := dockerFixture()
	want := fake.states[opts.Bindings[0].ContainerID]
	for _, mode := range []string{"normal", "missing", "null", "wrong_bool", "fractional", "duplicate", "invalid_port", "oversize", "utf8"} {
		t.Run(mode, func(t *testing.T) {
			m := apiInspectionFixture(want)
			switch mode {
			case "missing":
				delete(m, "Id")
			case "null":
				m["State"].(map[string]any)["Running"] = nil
			case "wrong_bool":
				m["State"].(map[string]any)["Running"] = "true"
			case "fractional":
				m["RestartCount"] = .5
			case "invalid_port":
				m["NetworkSettings"].(map[string]any)["Ports"] = []any{}
			}
			raw, _ := json.Marshal(m)
			if mode == "duplicate" {
				raw = []byte(strings.Replace(string(raw), "{", "{\"Id\":\"foreign\",", 1))
			}
			if mode == "oversize" {
				raw = []byte(strings.Repeat("x", 65537))
			}
			if mode == "utf8" {
				raw = []byte{0xff}
			}
			got, err := decodeAPIInspection(raw, 9081)
			if mode != "normal" {
				if !errors.Is(err, ErrDockerOutput) || !reflect.DeepEqual(got, dockerInspection{}) {
					t.Fatal("malformed inspection trusted", err)
				}
				return
			}
			if err != nil || !reflect.DeepEqual(got, want) {
				t.Fatal("projection differs from CLI contract", err, got, want)
			}
			saved, _ := json.Marshal(got)
			if strings.Contains(string(saved), "PRIVATE_FIXTURE") || strings.Contains(string(saved), "do-not-persist-env") {
				t.Fatal("Env leaked")
			}
		})
	}
}

func TestAPIInspectionCollectorNeverReentersCLIOrUnknownTargets(t *testing.T) {
	c, _, generation, _ := engineStatsHTTPFixture(t, "normal")
	c.daemon.invoke = func(context.Context, []string) ([]byte, error) {
		t.Error("periodic collector reentered CLI")
		return nil, ErrDockerCommand
	}
	r, err := c.Read(context.Background(), "replica-1", generation)
	if err != nil || r.Values == nil {
		t.Fatal("bound API collector failed", err)
	}
	if _, err := c.inspect(context.Background(), &ownedDockerTarget{binding: DockerBinding{ContainerID: strings.Repeat("b", 64)}}); !errors.Is(err, ErrDockerOwnership) {
		t.Fatal("unknown ID accepted", err)
	}
	meta := c.inspectionMetadata()
	if meta.InspectionTransport != "pinned_local_engine_api_v1" || meta.InspectionAPI != "1.51" || len(meta.InspectionEndpointSHA256) != 64 {
		t.Fatal(meta)
	}
}

func TestAPIInspectionIdentityFailuresAndBoundedCancellation(t *testing.T) {
	for _, mode := range []string{"apiidentitylater", "inspect_foreign", "inspect_image", "inspect_role", "inspect_restart"} {
		t.Run(mode, func(t *testing.T) {
			c, _, generation, calls := engineStatsHTTPFixture(t, mode)
			row, err := c.Read(context.Background(), "replica-1", generation)
			if !errors.Is(err, ErrDockerOwnership) || row.Values != nil || calls.Load() != 0 {
				t.Fatal("identity mismatch trusted/retried", err)
			}
		})
	}
	var inspections atomic.Int32
	c, _, _, calls := engineStatsHTTPFixture(t, "inspect_timeout", func() { inspections.Add(1) })
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	_, err := c.inspect(ctx, &ownedDockerTarget{binding: DockerBinding{ContainerID: c.targets["replica-1"].ContainerID}})
	if !errors.Is(err, context.DeadlineExceeded) || calls.Load() != 0 || inspections.Load() > 1 {
		t.Fatal("API cancellation lost", err)
	}
}

func TestRuntimeAPIInspectionKeepsPortAndGenerationValidationWithoutCLI(t *testing.T) {
	owner, fake, target := runtimeFetcherFixture(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/version":
			_ = json.NewEncoder(w).Encode(map[string]any{"ApiVersion": "1.51", "MinAPIVersion": "1.24", "Os": "linux", "Arch": "amd64"})
		case "/v1.51/info":
			_ = json.NewEncoder(w).Encode(map[string]any{"ID": owner.daemon.daemonID})
		case "/v1.51/containers/" + target.Binding.ContainerID + "/json":
			fake.mu.Lock()
			defer fake.mu.Unlock()
			_ = json.NewEncoder(w).Encode(apiInspectionFixture(fake.states[target.Binding.ContainerID]))
		default:
			t.Error("unregistered runtime inspection path", r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	client, err := newEngineStatsClientDial(context.Background(), owner.daemon, []engineStatsTarget{{Component: target.Component, ContainerID: target.Binding.ContainerID, ImageID: target.ImageID, Role: "replica"}}, func(ctx context.Context) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "tcp", server.Listener.Addr().String())
	})
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	owner.daemon.invoke = func(context.Context, []string) ([]byte, error) {
		t.Error("runtime API collector reentered CLI")
		return nil, ErrDockerCommand
	}
	fetch, closeHTTP := newRuntimeProbeFetcherInspect(owner, time.Second, client.inspect)
	defer closeHTTP()
	if row, err := fetch(context.Background(), target); err != nil || row.Observation == nil {
		t.Fatal("bound runtime API fetch failed", err)
	}
	fake.mu.Lock()
	state := fake.states[target.Binding.ContainerID]
	state.AdminBindings[0].HostPort = "9999"
	fake.states[state.ID] = state
	fake.mu.Unlock()
	if row, err := fetch(context.Background(), target); !errors.Is(err, ErrDockerOwnership) || row.Observation != nil {
		t.Fatal("foreign port accepted", err)
	}
}
