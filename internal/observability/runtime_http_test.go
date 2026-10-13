package observability

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"runtime"
	"strings"
	"testing"
)

func TestRuntimeHTTPIdentityAndReadOnly(t *testing.T) {
	o, err := NewRuntimeObserver("test_run", "replica-1", strings.Repeat("a", 32))
	if err != nil {
		t.Fatal(err)
	}
	o.files = runtimeFixture()
	w := httptest.NewRecorder()
	o.Handler().ServeHTTP(w, httptest.NewRequest("GET", "/admin/v1/runtime", nil))
	if w.Code != 200 {
		t.Fatalf("status=%d %s", w.Code, w.Body.String())
	}
	var doc map[string]any
	if err := json.Unmarshal(w.Body.Bytes(), &doc); err != nil {
		t.Fatal(err)
	}
	if doc["kind"] != "linux_runtime_observation" || doc["run_id"] != "test_run" || doc["boot_id"] != strings.Repeat("a", 32) || doc["gomaxprocs"] != float64(runtime.GOMAXPROCS(0)) || doc["process_rss_bytes"] != float64(12288) || doc["research_results"] != false {
		t.Fatalf("wrong actual data: %+v", doc)
	}
	if w.Body.Len() > 32768 || strings.Contains(w.Body.String(), "/proc/") || strings.Contains(w.Body.String(), "environment") {
		t.Fatal("unbounded/private response")
	}
	w = httptest.NewRecorder()
	o.Handler().ServeHTTP(w, httptest.NewRequest("POST", "/admin/v1/runtime", nil))
	if w.Code != 405 {
		t.Fatalf("POST=%d", w.Code)
	}
}

func TestRuntimeHTTPBadIdentityBusyAndCancelled(t *testing.T) {
	if _, err := NewRuntimeObserver("проверка", "реплика", ""); err != nil {
		t.Fatal("existing Unicode identity contract rejected", err)
	}
	for _, args := range [][3]string{{"", "router", strings.Repeat("a", 32)}, {" \n", "router", strings.Repeat("a", 32)}, {"run", "router", "bad"}} {
		if _, err := NewRuntimeObserver(args[0], args[1], args[2]); err == nil {
			t.Fatalf("invalid identity accepted: %q", args)
		}
	}
	o, err := NewRuntimeObserver("run", "router", strings.Repeat("b", 32))
	if err != nil {
		t.Fatal(err)
	}
	if o.gate == nil {
		t.Fatal("missing admission bound")
	}
	o.gate <- struct{}{}
	w := httptest.NewRecorder()
	o.Handler().ServeHTTP(w, httptest.NewRequest("GET", "/admin/v1/runtime", nil))
	<-o.gate
	if w.Code != http.StatusServiceUnavailable {
		t.Fatalf("busy=%d", w.Code)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	w = httptest.NewRecorder()
	o.Handler().ServeHTTP(w, httptest.NewRequest("GET", "/admin/v1/runtime", nil).WithContext(ctx))
	if w.Code == 200 || len(o.gate) != 0 {
		t.Fatalf("cancel response=%d/admission leak=%d", w.Code, len(o.gate))
	}
}
