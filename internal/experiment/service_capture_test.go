package experiment

import (
	"testing"
)

func TestServiceCaptureReadinessAcrossPipeChunks(t *testing.T) {
	for _, chunks := range [][]string{
		{"ARR_SERVICE_CONFIG {}\nreplica startup\nlistening data=127.0.0.1:1001 admin=127.0.0.1:1002\n"},
		{"ARR_SERVICE_CONFIG {}\nlisten", "ing data=127.0.0.1:1001 ad", "min=127.0.0.1:1002\nother log\n"},
	} {
		capture := &serviceCapture{ready: make(chan [2]string, 1)}
		for _, chunk := range chunks {
			if _, err := capture.Write([]byte(chunk)); err != nil {
				t.Fatal(err)
			}
		}
		select {
		case got := <-capture.ready:
			if got != ([2]string{"127.0.0.1:1001", "127.0.0.1:1002"}) {
				t.Fatal(got)
			}
		default:
			t.Fatal("complete listening line lost at pipe boundary")
		}
	}
}
