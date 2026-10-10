package contracts

import (
	"testing"
)

func TestWorkRequestStrict(t *testing.T) {
	valid := []byte(`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short"}`)
	var request WorkRequest
	if err := DecodeStrict(valid, &request); err != nil {
		t.Fatal(err)
	}
	if err := request.Validate(); err != nil {
		t.Fatal(err)
	}
	for _, body := range []string{
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short","oracle":1}`,
		`{"schema_version":1,"run_id":"r","run_id":"s","request_id":"r:0","work_index":0,"work_class":"short"}`,
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":-1,"work_class":"short"}`,
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_class":"short"}`,
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short"} {}`,
		`null`,
	} {
		var value WorkRequest
		if err := DecodeStrict([]byte(body), &value); err == nil && value.Validate() == nil {
			t.Fatal("accepted", body)
		}
	}
}

func TestAdminRequiredBooleansAndProbability(t *testing.T) {
	var state AdminState
	if err := DecodeStrict([]byte(`{"run_id":"r","event_id":"1","service_multiplier":1,"available":false,"fail_probability":0}`), &state); err != nil || state.Validate() != nil {
		t.Fatal(state, err)
	}
	for _, body := range []string{
		`{"run_id":"r","event_id":"1","service_multiplier":1,"fail_probability":0}`,
		`{"run_id":"r","event_id":"1","service_multiplier":1,"available":true,"fail_probability":2}`,
		`{"run_id":"r","event_id":"1","service_multiplier":0,"available":true,"fail_probability":0}`,
	} {
		var value AdminState
		if err := DecodeStrict([]byte(body), &value); err == nil && value.Validate() == nil {
			t.Fatal("accepted", body)
		}
	}
}
