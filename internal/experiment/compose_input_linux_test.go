package experiment

import (
	"syscall"
	"testing"
)

func TestComposeReadableInputSurvivesRestrictiveUmask(t *testing.T) {
	previous := syscall.Umask(0077)
	defer syscall.Umask(previous)
	verifyComposeReadableCopy(t)
}
