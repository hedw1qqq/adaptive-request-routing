//go:build !linux

package routing_test

import "time"

// Absence is explicit: BenchmarkE10Cycle emits no CPU metric on this platform.
func e10CPUTime() (time.Duration, bool, error) { return 0, false, nil }
