//go:build linux

package routing_test

import (
	"syscall"
	"time"
)

// Process CPU, not exclusive policy CPU; OS accounting precision is unqualified.
func e10CPUTime() (time.Duration, bool, error) {
	var usage syscall.Rusage
	if err := syscall.Getrusage(syscall.RUSAGE_SELF, &usage); err != nil {
		return 0, true, err
	}
	return time.Duration(usage.Utime.Sec+usage.Stime.Sec)*time.Second +
		time.Duration(usage.Utime.Usec+usage.Stime.Usec)*time.Microsecond, true, nil
}
