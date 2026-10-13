package observability

import (
	"io/fs"
	"strings"
)

func cgroupPath(value string) bool {
	if value == "/" {
		return true
	}
	if len(value) > 4096 || !strings.HasPrefix(value, "/") || !fs.ValidPath(value[1:]) || len(strings.Split(value, "/")) > 33 {
		return false
	}
	for _, c := range value {
		if !(c == '/' || c == '-' || c == '_' || c == '.' || c == ':' || c >= '0' && c <= '9' || c >= 'A' && c <= 'Z' || c >= 'a' && c <= 'z') {
			return false
		}
	}
	return true
}

// Derive paths only from validated kernel controller membership and matching
// mount roots, never from a request or configuration path.
func runtimeV1Roots(membership, mountinfo string) (map[string]string, bool) {
	members := map[string]string{}
	for _, line := range strings.Split(strings.TrimSpace(membership), "\n") {
		parts := strings.SplitN(line, ":", 3)
		if len(parts) != 3 || !cgroupPath(parts[2]) {
			return nil, false
		}
		if _, e := runtimeUint(parts[0]); e != nil {
			return nil, false
		}
		if parts[1] == "" {
			continue
		}
		for _, controller := range strings.Split(parts[1], ",") {
			if _, exists := members[controller]; exists {
				return nil, false
			}
			members[controller] = parts[2]
		}
	}
	allowed := map[string]map[string]bool{
		"memory": {"/sys/fs/cgroup/memory": true}, "cpuset": {"/sys/fs/cgroup/cpuset": true},
		"cpu":     {"/sys/fs/cgroup/cpu": true, "/sys/fs/cgroup/cpu,cpuacct": true, "/sys/fs/cgroup/cpuacct,cpu": true},
		"cpuacct": {"/sys/fs/cgroup/cpuacct": true, "/sys/fs/cgroup/cpu,cpuacct": true, "/sys/fs/cgroup/cpuacct,cpu": true},
	}
	roots := map[string]string{}
	for _, line := range strings.Split(mountinfo, "\n") {
		left, right, ok := strings.Cut(line, " - ")
		if !ok {
			continue
		}
		fields, tail := strings.Fields(left), strings.Fields(right)
		if len(tail) < 3 || tail[0] != "cgroup" {
			continue
		}
		if len(fields) < 6 || !cgroupPath(fields[3]) {
			return nil, false
		}
		for _, controller := range strings.Split(tail[2], ",") {
			mounts, needed := allowed[controller]
			if !needed {
				continue
			}
			member, exists := members[controller]
			if !exists || !mounts[fields[4]] {
				return nil, false
			}
			if _, exists := roots[controller]; exists {
				return nil, false
			}
			root := fields[3]
			var relative string
			switch {
			case member == root:
			case root == "/":
				relative = member[1:]
			case strings.HasPrefix(member, root+"/"):
				relative = strings.TrimPrefix(member, root+"/")
			default:
				return nil, false
			}
			value := strings.TrimPrefix(fields[4], "/")
			if relative != "" {
				value += "/" + relative
			}
			roots[controller] = value
		}
	}
	return roots, len(roots) == 4
}

func readRuntimeV1(r *RuntimeObservation, files fs.FS, membership, mountinfo string) bool {
	roots, ok := runtimeV1Roots(membership, mountinfo)
	if !ok {
		return false
	}
	version := "v1"
	r.CgroupVersion = &version
	read := func(controller, name, key string) string {
		v, e := readRuntimeFile(files, roots[controller]+"/"+name, 65536)
		if e != nil {
			r.Reasons[key] = "unavailable_or_invalid"
		}
		return strings.TrimSpace(v)
	}
	assign := func(key string, e error) {
		if e != nil {
			r.Reasons[key] = "unavailable_or_invalid"
		}
	}
	v := read("cpuset", "cpuset.effective_cpus", "cgroup_effective_cpus")
	var err error
	r.CgroupEffectiveCPUs, err = runtimeCPUs(v)
	assign("cgroup_effective_cpus", err)
	v = read("memory", "memory.limit_in_bytes", "cgroup_memory_limit_bytes")
	n, e := runtimeUint(v)
	if e != nil {
		assign("cgroup_memory_limit_bytes", e)
	} else if *n >= 1<<60 {
		r.Reasons["cgroup_memory_limit_bytes"] = "unlimited"
	} else {
		r.CgroupMemoryLimitBytes = n
	}
	v = read("memory", "memory.usage_in_bytes", "cgroup_memory_current_bytes")
	n, e = runtimeUint(v)
	if e != nil {
		assign("cgroup_memory_current_bytes", e)
	} else {
		r.CgroupMemoryCurrentBytes = n
	}
	v = read("cpuacct", "cpuacct.usage", "cgroup_cpu_seconds")
	n, e = runtimeUint(v)
	if e != nil {
		assign("cgroup_cpu_seconds", e)
	} else {
		seconds := float64(*n) / 1e9
		r.CgroupCPUSeconds = &seconds
	}
	v = read("cpu", "cpu.stat", "cgroup_cpu_stat")
	v, e = runtimeField(v, "throttled_time", false)
	if e != nil {
		assign("cgroup_throttled_seconds", e)
	} else {
		n, e = runtimeUint(v)
		if e != nil {
			assign("cgroup_throttled_seconds", e)
		} else {
			seconds := float64(*n) / 1e9
			r.CgroupThrottledSeconds = &seconds
		}
	}
	return true
}
