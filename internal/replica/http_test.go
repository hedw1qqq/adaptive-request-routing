package replica

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestHTTPDataAdminAndReadiness(t *testing.T) {
	p, err := New(config(), Options{})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = p.Close(context.Background()) })
	data, admin := DataHandler(p), AdminHandler(p)
	call := func(handler http.Handler, method, path, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	work := `{"schema_version":1,"run_id":"r","request_id":"r:a","work_index":0,"work_class":"short"}`
	if w := call(data, "POST", "/v1/work", work); w.Code != 200 || !strings.Contains(w.Body.String(), `"replica_id":"replica-a"`) {
		t.Fatal(w.Code, w.Body)
	}
	if w := call(data, "POST", "/v1/work", strings.Replace(work, `"work_index":0,`, "", 1)); w.Code != 400 {
		t.Fatal(w.Code)
	}
	if w := call(data, "POST", "/v1/work", strings.Repeat(" ", 4097)); w.Code != 413 {
		t.Fatal(w.Code)
	}
	if w := call(data, "GET", "/v1/work", ""); w.Code != 405 {
		t.Fatal(w.Code)
	}
	fault := `{"run_id":"r","event_id":"fault","service_multiplier":1,"available":true,"fail_probability":1}`
	if w := call(admin, "PUT", "/admin/v1/state", fault); w.Code != 200 {
		t.Fatal(w.Code, w.Body)
	}
	if w := call(admin, "GET", "/readyz", ""); w.Code != 503 {
		t.Fatal(w.Code)
	}
	if w := call(admin, "GET", "/healthz", ""); w.Code != 200 {
		t.Fatal(w.Code)
	}
	if w := call(data, "POST", "/v1/work", work); w.Code != 500 {
		t.Fatal(w.Code, w.Body)
	}
	if w := call(admin, "PUT", "/admin/v1/state", strings.Replace(fault, `"fail_probability":1`, `"fail_probability":0`, 1)); w.Code != 409 {
		t.Fatal(w.Code, w.Body)
	}
	recoverState := `{"run_id":"r","event_id":"recover","service_multiplier":1,"available":true,"fail_probability":0}`
	if w := call(admin, "PUT", "/admin/v1/state", recoverState); w.Code != 200 {
		t.Fatal(w.Code, w.Body)
	}
	if w := call(admin, "GET", "/readyz", ""); w.Code != 200 {
		t.Fatal(w.Code)
	}
}
