package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func engineStatsHTTPFixture(t *testing.T, mode string, inspectionHook ...func()) (*engineStatsClient, *fakeDocker, string, *atomic.Int32) {
	t.Helper()
	opts, fake := dockerFixture()
	daemon, e := newOwnedDocker(context.Background(), opts, fake.invoke)
	if e != nil {
		t.Fatal(e)
	}
	id := opts.Bindings[0].ContainerID
	state := fake.states[id]
	target := engineStatsTarget{Component: state.Service, ContainerID: id, ImageID: state.ImageID, Role: state.Role}
	var calls atomic.Int32
	var infoCalls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/version":
			api := "1.51"
			if mode == "oldapi" {
				api = "1.40"
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"ApiVersion": api, "MinAPIVersion": "1.24", "Os": "linux", "Arch": "amd64"})
		case "/v1.51/info":
			identity := "daemon-test"
			if mode == "apiidentity" || mode == "apiidentitylater" && infoCalls.Add(1) > 1 {
				identity = "foreign"
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"ID": identity})
		case "/v1.51/containers/" + id + "/json":
			if len(inspectionHook) == 1 {
				inspectionHook[0]()
			}
			if mode == "inspect_timeout" {
				<-r.Context().Done()
				return
			}
			fake.mu.Lock()
			s := fake.states[id]
			fake.mu.Unlock()
			body := apiInspectionFixture(s)
			switch mode {
			case "inspect_foreign":
				body["Id"] = strings.Repeat("b", 64)
			case "inspect_image":
				body["Image"] = "sha256:" + strings.Repeat("b", 64)
			case "inspect_role":
				body["Config"].(map[string]any)["Labels"].(map[string]any)["io.arr.role"] = "foreign"
			case "inspect_restart":
				body["RestartCount"] = 1
			}
			_ = json.NewEncoder(w).Encode(body)
		case "/v1.51/containers/" + id + "/stats":
			calls.Add(1)
			if r.Method != "GET" || r.URL.RawQuery != "stream=false&one-shot=true" {
				t.Error("unexpected mutation/query")
			}
			m := engineStatsFixture()
			switch mode {
			case "foreign":
				m["id"] = strings.Repeat("b", 64)
			case "generation":
				fake.mu.Lock()
				s := fake.states[id]
				s.StartedUTC = "2026-10-15T00:00:00Z"
				fake.states[id] = s
				fake.mu.Unlock()
			case "stopped":
				fake.mu.Lock()
				s := fake.states[id]
				s.Status, s.Running, s.FinishedUTC = "exited", false, "2026-10-15T00:00:02Z"
				fake.states[id] = s
				fake.mu.Unlock()
			case "stopped_zero_read", "zero_read_running", "zero_read_restarted", "zero_read_foreign", "zero_read_bad_counter":
				m["read"] = "0001-01-01T00:00:00Z"
				if mode != "zero_read_running" {
					fake.mu.Lock()
					s := fake.states[id]
					s.Status, s.Running, s.FinishedUTC = "exited", false, "2026-10-15T00:00:02Z"
					if mode == "zero_read_restarted" {
						s.StartedUTC = "2026-10-15T00:00:01Z"
					}
					if mode == "zero_read_foreign" {
						s.ImageID = "sha256:" + strings.Repeat("b", 64)
					}
					fake.states[id] = s
					fake.mu.Unlock()
				}
				if mode == "zero_read_bad_counter" {
					m["cpu_stats"] = map[string]any{"cpu_usage": map[string]any{"total_usage": -1}}
				}
			case "oversize":
				_, _ = w.Write([]byte(strings.Repeat("x", 65537)))
				return
			case "redirect":
				w.Header().Set("Location", "http://untrusted.invalid")
				w.WriteHeader(302)
				return
			case "http500":
				w.WriteHeader(500)
				_, _ = w.Write([]byte(`{"message":"unavailable"}`))
				return
			}
			_ = json.NewEncoder(w).Encode(m)
		default:
			t.Errorf("unregistered API path: %s", r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(server.Close)
	client, e := newEngineStatsClientDial(context.Background(), daemon, []engineStatsTarget{target}, func(ctx context.Context) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "tcp", server.Listener.Addr().String())
	})
	if mode == "oldapi" || mode == "apiidentity" {
		if e == nil {
			client.Close()
			t.Fatal("invalid bootstrap accepted")
		}
		return nil, fake, state.StartedUTC, &calls
	}
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(client.Close)
	return client, fake, state.StartedUTC, &calls
}

func TestEngineStatsTransportBindingAndFailureRetention(t *testing.T) {
	for _, mode := range []string{"normal", "foreign", "generation", "oversize", "redirect", "http500", "oldapi", "apiidentity"} {
		t.Run(mode, func(t *testing.T) {
			client, _, generation, calls := engineStatsHTTPFixture(t, mode)
			if client == nil {
				return
			}
			r, e := client.Read(context.Background(), "replica-1", generation)
			if mode == "normal" {
				if e != nil || r.Values == nil || r.Failure != nil || r.RuntimeVerified || r.ResourceVerified || r.ResearchResults {
					t.Fatal("invalid normal read", e)
				}
			} else {
				if e == nil || r.Values != nil || r.Failure == nil || r.HTTPStatus == nil {
					t.Fatal("failure trusted", e)
				}
				if mode != "redirect" && len(r.Body) == 0 {
					t.Fatal("raw failure discarded")
				}
			}
			if calls.Load() != 1 {
				t.Fatal("hidden retry/redirect", calls.Load())
			}
		})
	}
}

func TestEngineStatsCreatedAndCancelledNeverInventMeasurement(t *testing.T) {
	c, fake, _, calls := engineStatsHTTPFixture(t, "normal")
	id := c.targets["replica-1"].ContainerID
	fake.mu.Lock()
	state := fake.states[id]
	state.Status = "created"
	state.Running = false
	state.StartedUTC = "0001-01-01T00:00:00Z"
	fake.states[id] = state
	fake.mu.Unlock()
	r, e := c.Read(context.Background(), "replica-1", "")
	if e != nil || r.Failure == nil || *r.Failure != "not_running" || r.Values != nil || r.Body != nil || calls.Load() != 0 {
		t.Fatal("created container measured", e)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, e = c.Read(ctx, "replica-1", ""); !errors.Is(e, context.Canceled) {
		t.Fatal("cancel lost", e)
	}
	if _, _, _, e = c.get(context.Background(), "/v1.51/containers/foreign/json"); !errors.Is(e, ErrDockerOwnership) {
		t.Fatal("full inspect/unregistered ID permitted")
	}
}

func TestEngineStatsEndpointRejectsRemoteTraversalAndCredentials(t *testing.T) {
	for _, endpoint := range []string{"tcp://127.0.0.1:2375", "ssh://host", "unix:///a/../docker.sock", "unix://host/docker.sock", "unix:///docker.sock?token=x", "npipe:////./pipe/../foreign", "npipe:////server/pipe/docker"} {
		if _, _, e := statsEndpoint(endpoint); e == nil {
			t.Fatal("unsafe stats endpoint", endpoint)
		}
	}
	for _, endpoint := range []string{"unix:///var/run/docker.sock", "npipe:////./pipe/dockerDesktopLinuxEngine"} {
		if _, _, e := statsEndpoint(endpoint); e != nil {
			t.Fatal("canonical local endpoint rejected", e)
		}
	}
}

func engineStatsFixture() map[string]any {
	return map[string]any{"id": strings.Repeat("a", 64), "read": "2026-10-15T00:00:01Z", "cpu_stats": map[string]any{"cpu_usage": map[string]any{"total_usage": uint64(1250000000)}, "throttling_data": map[string]any{"throttled_time": uint64(250000000)}}, "memory_stats": map[string]any{"usage": uint64(8192), "limit": uint64(1 << 20)}}
}
func TestEngineStatsDecoderUnitsAndUnknown(t *testing.T) {
	m := engineStatsFixture()
	raw, _ := json.Marshal(m)
	d, e := decodeEngineStats(raw, strings.Repeat("a", 64))
	if e != nil {
		t.Fatal(e)
	}
	if d.CPUSeconds == nil || *d.CPUSeconds != 1.25 || d.ThrottledSeconds == nil || *d.ThrottledSeconds != .25 || d.MemoryUsageBytes == nil || *d.MemoryUsageBytes != 8192 {
		t.Fatal("wrong ns/bytes/cgroup projection")
	}
	delete(m, "cpu_stats")
	m["memory_stats"] = map[string]any{"usage": 0}
	raw, _ = json.Marshal(m)
	d, e = decodeEngineStats(raw, strings.Repeat("a", 64))
	if e != nil || d.CPUSeconds != nil || d.MemoryLimitBytes != nil || d.MemoryUsageBytes == nil || *d.MemoryUsageBytes != 0 || d.Reasons["cpu_seconds"] == "" {
		t.Fatal("missing became zero", e)
	}
	delete(m, "id")
	raw, _ = json.Marshal(m)
	d, e = decodeEngineStats(raw, strings.Repeat("a", 64))
	if e != nil || d.ResponseID != nil || d.Reasons["response_id"] != "field_unavailable" {
		t.Fatal("optional body identity guessed", e)
	}
}
func TestEngineStatsDecoderRejectsForeignMalformedAndTypes(t *testing.T) {
	for _, kind := range []string{"id", "read", "duplicate", "bool", "negative", "fractional", "overflow", "utf8", "oversize", "shape"} {
		t.Run(kind, func(t *testing.T) {
			m := engineStatsFixture()
			switch kind {
			case "id":
				m["id"] = strings.Repeat("b", 64)
			case "read":
				m["read"] = "0001-01-01T00:00:00Z"
			case "bool":
				m["memory_stats"] = map[string]any{"usage": false}
			case "negative":
				m["memory_stats"] = map[string]any{"usage": -1}
			case "fractional":
				m["memory_stats"] = map[string]any{"usage": .5}
			case "overflow":
				m["memory_stats"] = map[string]any{"usage": json.Number("18446744073709551616")}
			case "shape":
				m["cpu_stats"] = "bad"
			}
			raw, _ := json.Marshal(m)
			if kind == "duplicate" {
				raw = []byte(strings.Replace(string(raw), "{", "{\"read\":\"2026-10-15T00:00:01Z\",", 1))
			}
			if kind == "utf8" {
				raw = []byte{0xff}
			}
			if kind == "oversize" {
				raw = []byte(strings.Repeat("x", 65537))
			}
			if _, e := decodeEngineStats(raw, strings.Repeat("a", 64)); e == nil {
				t.Fatal("invalid stats accepted")
			}
		})
	}
}
