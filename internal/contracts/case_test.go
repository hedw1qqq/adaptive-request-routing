package contracts

import "testing"

func TestDecodeRejectsCaseAliases(t *testing.T) {
	for _, body := range []string{
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short","WORK_INDEX":1}`,
		`{"schema_version":1,"run_id":"r","request_id":"r:0","work_index":0,"work_class":"short","WorkClass":"long"}`,
	} {
		var request WorkRequest
		if err := DecodeStrict([]byte(body), &request); err == nil {
			t.Fatal("case alias accepted", request)
		}
	}
}
