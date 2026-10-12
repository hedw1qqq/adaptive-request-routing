package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// All output is retained, but bounded; readiness is the actual ServePair notice.
type serviceCapture struct {
	mu        sync.Mutex
	b         bytes.Buffer
	ready     chan [2]string
	lineStart int
}

func (s *serviceCapture) Write(b []byte) (int, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.b.Len()+len(b) > 2<<20 {
		return 0, io.ErrShortWrite
	}
	previous := s.b.Len()
	_, _ = s.b.Write(b)
	raw := s.b.Bytes()
	for i := previous; i < len(raw); i++ {
		if raw[i] != '\n' {
			continue
		}
		line := string(raw[s.lineStart:i])
		s.lineStart = i + 1
		if !strings.HasPrefix(line, "listening data=") {
			continue
		}
		var pair [2]string
		if _, err := fmt.Sscanf(line, "listening data=%s admin=%s", &pair[0], &pair[1]); err == nil {
			select {
			case s.ready <- pair:
			default:
			}
		}
	}
	return len(b), nil
}
func (s *serviceCapture) snapshot() []byte {
	s.mu.Lock()
	defer s.mu.Unlock()
	return bytes.Clone(s.b.Bytes())
}

type serviceChild struct {
	cmd       *exec.Cmd
	out, logs *serviceCapture
	done      chan struct{}
	err       error
	once      sync.Once
}

func (c *serviceChild) stop() error {
	c.once.Do(func() {
		select {
		case <-c.done:
			return
		default:
		}
		_ = c.cmd.Process.Signal(syscall.SIGTERM)
		timer := time.NewTimer(10 * time.Second)
		defer timer.Stop()
		select {
		case <-c.done:
		case <-timer.C:
			_ = c.cmd.Process.Kill()
			<-c.done
			c.err = errors.Join(c.err, errors.New("forced fixture cleanup"))
		}
	})
	return c.err
}

func TestServiceConfigLive(t *testing.T) {
	root, routerBinary, replicaBinary := os.Getenv("ARR_SERVICE_CONFIG_FIXTURE_DIR"), os.Getenv("ARR_ROUTER_BINARY"), os.Getenv("ARR_REPLICA_BINARY")
	if root == "" {
		t.Skip("ARR_SERVICE_CONFIG_FIXTURE_DIR not set")
	}
	if runtime.GOOS == "windows" {
		t.Skip("actual child SIGTERM fixture requires Unix")
	}
	if err := os.Mkdir(root, 0700); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	t.Cleanup(cancel)
	write := func(name string, value any) {
		t.Helper()
		b, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(root, name), b, 0600); err != nil {
			t.Fatal(err)
		}
	}
	start := func(binary, name string, args []string) (*serviceChild, [2]string) {
		t.Helper()
		if binary == "" {
			t.Fatal("compiled service binary required")
		}
		child := &serviceChild{cmd: exec.CommandContext(ctx, binary, args...), out: &serviceCapture{}, logs: &serviceCapture{ready: make(chan [2]string, 1)}, done: make(chan struct{})}
		// The explicit file must override an ambient process setting.
		for _, v := range os.Environ() {
			if !strings.HasPrefix(v, "GOMAXPROCS=") {
				child.cmd.Env = append(child.cmd.Env, v)
			}
		}
		child.cmd.Env = append(child.cmd.Env, "GOMAXPROCS=9")
		child.cmd.Stdout, child.cmd.Stderr = child.out, child.logs
		if err := child.cmd.Start(); err != nil {
			t.Fatal(err)
		}
		go func() { child.err = child.cmd.Wait(); close(child.done) }()
		t.Cleanup(func() {
			if err := child.stop(); err != nil {
				t.Error(name, err)
			}
			for suffix, raw := range map[string][]byte{"stdout": child.out.snapshot(), "stderr": child.logs.snapshot()} {
				if err := os.WriteFile(filepath.Join(root, name+"."+suffix), raw, 0600); err != nil {
					t.Error(err)
				}
			}
		})
		select {
		case pair := <-child.logs.ready:
			return child, pair
		case <-child.done:
			t.Fatal(name, "early exit", child.err, string(child.logs.snapshot()))
		case <-ctx.Done():
			t.Fatal(ctx.Err())
		}
		return child, [2]string{}
	}
	c := serviceFixture(t)
	c.Replicas.Count = 2
	c.Replicas.Endpoints = c.Replicas.Endpoints[:2]
	c.InitialStates = c.InitialStates[:2]
	c.InitialStates[0].State.ServiceMultiplier = 2
	c.Policy.Epsilon = 0
	c.Observations.PairTraceFraction = 1
	c.Resources.Router.GOMAXPROCS, c.Resources.Replica.GOMAXPROCS = 1, 2
	var leases []net.Listener
	var addresses [][2]string
	for i := 0; i < 2; i++ {
		var pair [2]string
		for j := 0; j < 2; j++ {
			l, err := net.Listen("tcp", "127.0.0.1:0")
			if err != nil {
				t.Fatal(err)
			}
			leases = append(leases, l)
			t.Cleanup(func() { _ = l.Close() })
			pair[j] = l.Addr().String()
		}
		addresses = append(addresses, pair)
		c.Replicas.Endpoints[i].URL = "http://" + pair[0]
	}
	if err := c.Validate(); err != nil {
		t.Fatal(err)
	}
	write("config.json", c)
	configPath := filepath.Join(root, "config.json")
	runID := "service_config_live"
	var children []*serviceChild
	var targets []AdminTarget
	for i, e := range c.Replicas.Endpoints {
		_ = leases[2*i].Close()
		_ = leases[2*i+1].Close()
		child, actual := start(replicaBinary, e.ID, []string{"--config", configPath, "--run-id", runID, "--id", e.ID, "--listen", addresses[i][0], "--admin-listen", addresses[i][1]})
		if actual != addresses[i] {
			t.Fatal("bound ports differ", actual, addresses[i])
		}
		children = append(children, child)
		targets = append(targets, AdminTarget{ID: e.ID, Origin: "http://" + actual[1]})
	}
	client := &http.Client{Timeout: 5 * time.Second}
	defer client.CloseIdleConnections()
	for _, target := range targets {
		res, err := client.Get(target.Origin + "/readyz")
		if err != nil {
			t.Fatal(err)
		}
		_, err = io.Copy(io.Discard, res.Body)
		_ = res.Body.Close()
		if err != nil || res.StatusCode != 200 {
			t.Fatal(res.StatusCode, err)
		}
	}
	preRequest := contracts.WorkRequest{SchemaVersion: 1, RunID: runID, RequestID: runID + ":pre-init", WorkIndex: 999, WorkClass: "short"}
	preRaw, _ := json.Marshal(preRequest)
	preResponse, err := client.Post(c.Replicas.Endpoints[0].URL+"/v1/work", "application/json", bytes.NewReader(preRaw))
	if err != nil {
		t.Fatal(err)
	}
	preBody, err := io.ReadAll(io.LimitReader(preResponse.Body, 8193))
	_ = preResponse.Body.Close()
	if err != nil || preResponse.StatusCode != 200 {
		t.Fatal("pre-initialize work", err)
	}
	write("pre-initialize-request.json", map[string]any{"request": preRequest, "status": preResponse.StatusCode, "response": json.RawMessage(preBody)})
	controller, err := NewController(runID, targets, ControlOptions{Timeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	defer controller.Close()
	initial, err := controller.Initialize(ctx, c)
	if err != nil {
		t.Fatal(err)
	}
	write("initialization.json", initial)
	a := []string{"--config", configPath, "--run-id", runID, "--listen", "127.0.0.1:0", "--admin-listen", "127.0.0.1:0", "--trace-file", filepath.Join(root, "traces.jsonl"), "--health-file", filepath.Join(root, "health.jsonl")}
	for _, target := range targets {
		a = append(a, "--replica-admin", target.ID+"="+target.Origin)
	}
	routerChild, pair := start(routerBinary, "router", a)
	var observations []map[string]any
	post := func(index uint64) {
		t.Helper()
		request := contracts.WorkRequest{SchemaVersion: 1, RunID: runID, RequestID: fmt.Sprintf("%s:%d", runID, index), WorkIndex: index, WorkClass: "short"}
		body, _ := json.Marshal(request)
		res, err := client.Post("http://"+pair[0]+"/v1/work", "application/json", bytes.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		raw, err := io.ReadAll(io.LimitReader(res.Body, 8193))
		_ = res.Body.Close()
		if err != nil || res.StatusCode != 200 {
			t.Fatal("work", res.StatusCode, err, string(raw))
		}
		observations = append(observations, map[string]any{"request": request, "status": res.StatusCode, "response": json.RawMessage(raw)})
	}
	for i := uint64(0); i < 32; i++ {
		post(i)
	}
	for _, target := range targets {
		state := contracts.AdminState{RunID: runID, EventID: "long-service", ServiceMultiplier: 190, Available: true}
		raw, _ := json.Marshal(state)
		request, err := http.NewRequestWithContext(ctx, http.MethodPut, target.Origin+"/admin/v1/state", bytes.NewReader(raw))
		if err != nil {
			t.Fatal(err)
		}
		request.Header.Set("Content-Type", "application/json")
		res, err := client.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = io.Copy(io.Discard, res.Body)
		_ = res.Body.Close()
		if res.StatusCode != 200 {
			t.Fatal("fault application", res.StatusCode)
		}
	}
	post(32) // 17ms*190=3.23s, beyond the old3s HTTP write budget.
	write("requests.json", observations)
	if err := routerChild.stop(); err != nil {
		t.Fatal(err)
	}
	for _, child := range children {
		if err := child.stop(); err != nil {
			t.Fatal(err)
		}
	}
	write("fixture.json", map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "service_config_functional_fixture", "run_id": runID, "client_count": len(observations), "research_results": false, "resource_verified": false, "h1_eligible": false, "h2_eligible": false, "children_joined": true})
	t.Log("actual compiled services:33successful requests, including3.23s service; config/runtime/raw retained")
}
