//go:build linux

package experiment

import "github.com/hedw1qqq/adaptive-request-routing/internal/observability"

func observePlatformEnvironment(r *runnerEnvironment) {
	v := observability.ReadLocalRuntime()
	r.Kernel, r.CPUModel, r.RAMBytes = v.Kernel, v.CPUModel, v.HostRAMBytes
	for _, field := range []struct {
		name    string
		unknown bool
	}{{"kernel", r.Kernel == nil}, {"cpu_model", r.CPUModel == nil}, {"ram_bytes", r.RAMBytes == nil}} {
		if field.unknown {
			r.Reasons[field.name] = "unavailable_or_invalid"
		}
	}
}
