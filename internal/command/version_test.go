package command

import (
	"bytes"
	"strings"
	"testing"
)

func TestVersionAndUnavailableRuntime(t *testing.T) {
	var out bytes.Buffer
	if err := VersionOnly("router", []string{"--version"}, &out); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "protocol=2 schema=1") {
		t.Fatal(out.String())
	}
	if err := VersionOnly("router", nil, &out); err == nil {
		t.Fatal("scaffold cannot report working runtime")
	}
}
