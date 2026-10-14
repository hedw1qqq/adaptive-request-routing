//go:build !linux && !windows

package experiment

func observePlatformEnvironment(r *runnerEnvironment) {
	for _, field := range []string{"kernel", "cpu_model", "ram_bytes"} {
		r.Reasons[field] = "unsupported"
	}
}
