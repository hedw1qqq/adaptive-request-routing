package observability

import (
	"errors"
	"fmt"
	"io"
	"io/fs"
	"math"
	"os"
	"sort"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

// RuntimeObservation keeps unavailable kernel measurements explicit.
type RuntimeObservation struct {
	ProcessAllowedCPUs       *string           `json:"process_allowed_cpus"`
	ProcessRSSBytes          *uint64           `json:"process_rss_bytes"`
	CgroupEffectiveCPUs      *string           `json:"cgroup_effective_cpus"`
	CgroupMemoryLimitBytes   *uint64           `json:"cgroup_memory_limit_bytes"`
	CgroupMemoryCurrentBytes *uint64           `json:"cgroup_memory_current_bytes"`
	CgroupCPUSeconds         *float64          `json:"cgroup_cpu_seconds"`
	CgroupThrottledSeconds   *float64          `json:"cgroup_throttled_seconds"`
	HostLoad                 *float64          `json:"host_load"`
	HostRAMBytes             *uint64           `json:"host_ram_bytes"`
	HostLogicalCPUs          *uint64           `json:"host_logical_cpus"`
	CPUModel                 *string           `json:"cpu_model"`
	Kernel                   *string           `json:"kernel"`
	CgroupVersion            *string           `json:"cgroup_version"`
	Reasons                  map[string]string `json:"reasons"`
}

var errRuntimeValue = errors.New("invalid runtime value")

// ReadLocalRuntime reuses the fixed-path bounded Linux reader for runner-host
// observations. Callers must keep these separate from a remote engine domain.
func ReadLocalRuntime() RuntimeObservation { return readRuntimeFiles(os.DirFS("/")) }

// CanonicalRuntimeCPUSet compares CPU lists without querying/changing affinity.
func CanonicalRuntimeCPUSet(value string) (string, error) {
	v, e := runtimeCPUs(value)
	if e != nil {
		return "", e
	}
	return *v, nil
}

// Only fixed paths from this module reach this reader. Proc files often report
// size zero, so bound actual bytes instead of trusting stat.Size.
func readRuntimeFile(files fs.FS, name string, limit int64) (string, error) {
	if links, ok := files.(fs.ReadLinkFS); ok {
		info, err := links.Lstat(name)
		if err != nil || !info.Mode().IsRegular() {
			return "", errRuntimeValue
		}
		if strings.HasPrefix(name, "sys/fs/cgroup/") {
			parts := strings.Split(name, "/")
			for i := 1; i < len(parts); i++ {
				parent := strings.Join(parts[:i], "/")
				info, err := links.Lstat(parent)
				if err != nil || !info.IsDir() || info.Mode()&fs.ModeSymlink != 0 {
					return "", errRuntimeValue
				}
			}
		}
	}
	f, err := files.Open(name)
	if err != nil {
		return "", err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() {
		return "", errRuntimeValue
	}
	b, err := io.ReadAll(io.LimitReader(f, limit+1))
	if err != nil {
		return "", err
	}
	if int64(len(b)) > limit || !utf8.Valid(b) || strings.IndexByte(string(b), 0) >= 0 {
		return "", errRuntimeValue
	}
	return string(b), nil
}

func runtimeUint(v string) (*uint64, error) {
	if v == "" || len(v) > 20 {
		return nil, errRuntimeValue
	}
	for _, c := range v {
		if c < '0' || c > '9' {
			return nil, errRuntimeValue
		}
	}
	n, err := strconv.ParseUint(v, 10, 64)
	return &n, err
}
func runtimeKB(v string) (*uint64, error) {
	f := strings.Fields(v)
	if len(f) != 2 || f[1] != "kB" {
		return nil, errRuntimeValue
	}
	n, err := runtimeUint(f[0])
	if err != nil || *n > math.MaxUint64/1024 {
		return nil, errRuntimeValue
	}
	value := *n * 1024
	return &value, nil
}
func runtimeCPUs(v string) (*string, error) {
	if len(v) == 0 || len(v) > 32768 {
		return nil, errRuntimeValue
	}
	seen := map[uint64]bool{}
	for _, part := range strings.Split(v, ",") {
		parts := strings.Split(part, "-")
		if len(parts) > 2 {
			return nil, errRuntimeValue
		}
		start, err := runtimeUint(parts[0])
		if err != nil || *start > 65535 {
			return nil, errRuntimeValue
		}
		end := *start
		if len(parts) == 2 {
			last, err := runtimeUint(parts[1])
			if err != nil || *last > 65535 || *last < *start {
				return nil, errRuntimeValue
			}
			end = *last
		}
		if end-*start+1 > 4096 || uint64(len(seen))+end-*start+1 > 4096 {
			return nil, errRuntimeValue
		}
		for i := *start; i <= end; i++ {
			if seen[i] {
				return nil, errRuntimeValue
			}
			seen[i] = true
		}
	}
	ids := make([]int, 0, len(seen))
	for i := range seen {
		ids = append(ids, int(i))
	}
	sort.Ints(ids)
	var pieces []string
	for i := 0; i < len(ids); i++ {
		first, last := ids[i], ids[i]
		for i+1 < len(ids) && ids[i+1] == last+1 {
			i++
			last = ids[i]
		}
		s := strconv.Itoa(first)
		if last != first {
			s += "-" + strconv.Itoa(last)
		}
		pieces = append(pieces, s)
	}
	canonical := strings.Join(pieces, ",")
	return &canonical, nil
}
func runtimeField(body, key string, colon bool) (string, error) {
	value, count := "", 0
	for _, line := range strings.Split(body, "\n") {
		var k, v string
		var ok bool
		if colon {
			k, v, ok = strings.Cut(line, ":")
		} else {
			k, v, ok = strings.Cut(line, " ")
		}
		if ok && strings.TrimSpace(k) == key {
			count++
			value = strings.TrimSpace(v)
		}
	}
	if count != 1 || value == "" {
		return "", errRuntimeValue
	}
	return value, nil
}
func runtimeText(v string, limit int) (*string, error) {
	if len(v) == 0 || len(v) > limit || strings.IndexFunc(v, unicode.IsControl) >= 0 {
		return nil, errRuntimeValue
	}
	return &v, nil
}

func readRuntimeFiles(files fs.FS) RuntimeObservation {
	r := RuntimeObservation{Reasons: map[string]string{}}
	read := func(name, key string, limit int64) string {
		b, e := readRuntimeFile(files, name, limit)
		if e != nil {
			r.Reasons[key] = "unavailable_or_invalid"
		}
		return b
	}
	assign := func(key string, e error) {
		if e != nil {
			r.Reasons[key] = "unavailable_or_invalid"
		}
	}
	status := read("proc/self/status", "process_status", 65536)
	if v, e := runtimeField(status, "VmRSS", true); e == nil {
		r.ProcessRSSBytes, e = runtimeKB(v)
		assign("process_rss_bytes", e)
	} else {
		assign("process_rss_bytes", e)
	}
	if v, e := runtimeField(status, "Cpus_allowed_list", true); e == nil {
		r.ProcessAllowedCPUs, e = runtimeCPUs(v)
		assign("process_allowed_cpus", e)
	} else {
		assign("process_allowed_cpus", e)
	}
	mem := read("proc/meminfo", "host_ram_bytes", 65536)
	if v, e := runtimeField(mem, "MemTotal", true); e == nil {
		r.HostRAMBytes, e = runtimeKB(v)
		assign("host_ram_bytes", e)
	} else {
		assign("host_ram_bytes", e)
	}
	kernel := strings.TrimSpace(read("proc/sys/kernel/osrelease", "kernel", 65536))
	var err error
	r.Kernel, err = runtimeText(kernel, 128)
	assign("kernel", err)
	load := strings.Fields(read("proc/loadavg", "host_load", 65536))
	if len(load) != 5 {
		assign("host_load", errRuntimeValue)
	} else {
		v, e := strconv.ParseFloat(load[0], 64)
		if e != nil || math.IsNaN(v) || math.IsInf(v, 0) || v < 0 {
			assign("host_load", errRuntimeValue)
		} else {
			r.HostLoad = &v
		}
	}
	cpu := read("proc/cpuinfo", "cpuinfo", 1<<20)
	processors := map[uint64]bool{}
	model := ""
	invalidCPU, invalidModel := false, false
	for _, line := range strings.Split(cpu, "\n") {
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		k, v = strings.TrimSpace(k), strings.TrimSpace(v)
		if k == "processor" {
			n, e := runtimeUint(v)
			if e != nil || *n > 65535 || processors[*n] || len(processors) >= 4096 {
				invalidCPU = true
			} else {
				processors[*n] = true
			}
		}
		if k == "model name" || k == "Hardware" {
			if model != "" && model != v {
				invalidModel = true
			}
			model = v
		}
	}
	if !invalidCPU && len(processors) > 0 {
		n := uint64(len(processors))
		r.HostLogicalCPUs = &n
	} else {
		assign("host_logical_cpus", errRuntimeValue)
	}
	if !invalidModel {
		r.CPUModel, err = runtimeText(model, 256)
		assign("cpu_model", err)
	} else {
		assign("cpu_model", errRuntimeValue)
	}
	membership := read("proc/self/cgroup", "cgroup_layout", 65536)
	mountinfo := read("proc/self/mountinfo", "cgroup_layout", 65536)
	if strings.TrimSpace(membership) != "0::/" {
		if !readRuntimeV1(&r, files, membership, mountinfo) {
			r.Reasons["cgroup_layout"] = "unsupported_or_unavailable"
			return r
		}
		checkRuntimeMembership(&r, files, membership, mountinfo)
		return r
	}
	validMount, mounts := false, 0
	for _, line := range strings.Split(mountinfo, "\n") {
		left, right, ok := strings.Cut(line, " - ")
		if !ok {
			continue
		}
		fields := strings.Fields(left)
		tail := strings.Fields(right)
		if len(tail) > 0 && tail[0] == "cgroup2" {
			mounts++
			validMount = len(fields) >= 6 && fields[3] == "/" && fields[4] == "/sys/fs/cgroup"
		}
	}
	_, controllersErr := readRuntimeFile(files, "sys/fs/cgroup/cgroup.controllers", 65536)
	if strings.TrimSpace(membership) != "0::/" || mounts != 1 || !validMount || controllersErr != nil {
		r.Reasons["cgroup_layout"] = "unsupported_or_unavailable"
		return r
	}
	version := "v2"
	r.CgroupVersion = &version
	v := strings.TrimSpace(read("sys/fs/cgroup/cpuset.cpus.effective", "cgroup_effective_cpus", 65536))
	r.CgroupEffectiveCPUs, err = runtimeCPUs(v)
	assign("cgroup_effective_cpus", err)
	v = strings.TrimSpace(read("sys/fs/cgroup/memory.max", "cgroup_memory_limit_bytes", 65536))
	if v == "max" {
		r.Reasons["cgroup_memory_limit_bytes"] = "unlimited"
	} else {
		r.CgroupMemoryLimitBytes, err = runtimeUint(v)
		if err != nil {
			r.CgroupMemoryLimitBytes = nil
		}
		assign("cgroup_memory_limit_bytes", err)
	}
	v = strings.TrimSpace(read("sys/fs/cgroup/memory.current", "cgroup_memory_current_bytes", 65536))
	r.CgroupMemoryCurrentBytes, err = runtimeUint(v)
	if err != nil {
		r.CgroupMemoryCurrentBytes = nil
	}
	assign("cgroup_memory_current_bytes", err)
	counters := read("sys/fs/cgroup/cpu.stat", "cgroup_cpu_stat", 65536)
	for _, pair := range []struct {
		key, field string
		target     **float64
	}{{"usage_usec", "cgroup_cpu_seconds", &r.CgroupCPUSeconds}, {"throttled_usec", "cgroup_throttled_seconds", &r.CgroupThrottledSeconds}} {
		v, e := runtimeField(counters, pair.key, false)
		if e == nil {
			n, e := runtimeUint(v)
			if e == nil {
				seconds := float64(*n) / 1e6
				*pair.target = &seconds
			} else {
				assign(pair.field, e)
			}
		} else {
			assign(pair.field, e)
		}
	}
	checkRuntimeMembership(&r, files, membership, mountinfo)
	return r
}

func checkRuntimeMembership(r *RuntimeObservation, files fs.FS, membership, mountinfo string) {
	memberAfter, e := readRuntimeFile(files, "proc/self/cgroup", 65536)
	mountAfter, e2 := readRuntimeFile(files, "proc/self/mountinfo", 65536)
	if e != nil || e2 != nil || memberAfter != membership || mountAfter != mountinfo {
		r.CgroupVersion = nil
		r.CgroupEffectiveCPUs = nil
		r.CgroupMemoryLimitBytes = nil
		r.CgroupMemoryCurrentBytes = nil
		r.CgroupCPUSeconds = nil
		r.CgroupThrottledSeconds = nil
		r.Reasons["cgroup_layout"] = "changed_during_observation"
	}
}

// Runtime value errors deliberately omit paths, contents and environment.
func runtimeError() error { return fmt.Errorf("runtime observation: %w", errRuntimeValue) }
