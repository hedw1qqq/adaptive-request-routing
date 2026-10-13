package observability

import (
	"io/fs"
	"strings"
	"testing"
	"testing/fstest"
)

type changingRuntimeFS struct {
	fs.FS
	reads int
}

func (f *changingRuntimeFS) Open(name string) (fs.File, error) {
	if name == "proc/self/cgroup" {
		f.reads++
		if f.reads > 1 {
			return fstest.MapFS{name: &fstest.MapFile{Data: []byte("0::/foreign\n")}}.Open(name)
		}
	}
	return f.FS.Open(name)
}

func runtimeFixture() fstest.MapFS {
	values := map[string]string{
		"proc/self/status":                    "VmRSS:\t12 kB\nCpus_allowed_list:\t0-1,3\n",
		"proc/self/cgroup":                    "0::/\n",
		"proc/self/mountinfo":                 "29 23 0:26 / /sys/fs/cgroup ro,nosuid,nodev,noexec - cgroup2 cgroup rw\n",
		"proc/cpuinfo":                        "processor : 0\nmodel name : Test CPU\n\nprocessor : 1\nmodel name : Test CPU\n",
		"proc/meminfo":                        "MemTotal: 1000 kB\n",
		"proc/loadavg":                        "0.25 0.20 0.10 1/10 5\n",
		"proc/sys/kernel/osrelease":           "6.8-test\n",
		"sys/fs/cgroup/cgroup.controllers":    "cpu cpuset memory\n",
		"sys/fs/cgroup/cpuset.cpus.effective": "0-1,3\n",
		"sys/fs/cgroup/memory.max":            "1048576\n",
		"sys/fs/cgroup/memory.current":        "524288\n",
		"sys/fs/cgroup/cpu.stat":              "usage_usec 1500000\nuser_usec 1000000\nsystem_usec 500000\nthrottled_usec 250000\n",
	}
	f := fstest.MapFS{}
	for k, v := range values {
		f[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return f
}

func TestRuntimeKernelUnitsAndSeparateMemoryDomains(t *testing.T) {
	r := readRuntimeFiles(runtimeFixture())
	if r.ProcessRSSBytes == nil || *r.ProcessRSSBytes != 12288 || r.CgroupMemoryCurrentBytes == nil || *r.CgroupMemoryCurrentBytes != 524288 || r.CgroupMemoryLimitBytes == nil || *r.CgroupMemoryLimitBytes != 1048576 {
		t.Fatalf("memory units/domains: %+v", r)
	}
	if r.ProcessAllowedCPUs == nil || *r.ProcessAllowedCPUs != "0-1,3" || r.CgroupCPUSeconds == nil || *r.CgroupCPUSeconds != 1.5 || r.CgroupThrottledSeconds == nil || *r.CgroupThrottledSeconds != .25 || r.HostLoad == nil || *r.HostLoad != .25 || len(r.Reasons) != 0 {
		t.Fatalf("kernel fields: %+v", r)
	}
}

func TestRuntimeUnavailableIsNotZero(t *testing.T) {
	for name, value := range map[string]string{"max": "max\n", "malformed": "nope\n", "overflow": "18446744073709551616\n", "oversized": strings.Repeat("1", 65537)} {
		t.Run(name, func(t *testing.T) {
			f := runtimeFixture()
			f["sys/fs/cgroup/memory.max"] = &fstest.MapFile{Data: []byte(value)}
			r := readRuntimeFiles(f)
			if r.CgroupMemoryLimitBytes != nil || r.Reasons["cgroup_memory_limit_bytes"] == "" {
				t.Fatalf("invented limit: %+v", r)
			}
		})
	}
	f := runtimeFixture()
	delete(f, "sys/fs/cgroup/cpu.stat")
	r := readRuntimeFiles(f)
	if r.CgroupCPUSeconds != nil || r.CgroupThrottledSeconds != nil || r.Reasons["cgroup_cpu_seconds"] == "" {
		t.Fatalf("missing counter not explicit: %+v", r)
	}
}

func TestRuntimeDoesNotGuessCgroupPaths(t *testing.T) {
	for _, membership := range []string{"0::/foreign\n", "0::/../foreign\n", "1:memory:/\n", "0::/\n0::/\n"} {
		f := runtimeFixture()
		f["proc/self/cgroup"] = &fstest.MapFile{Data: []byte(membership)}
		r := readRuntimeFiles(f)
		if r.CgroupMemoryLimitBytes != nil || r.CgroupCPUSeconds != nil || r.Reasons["cgroup_layout"] == "" {
			t.Fatalf("unsafe layout %q accepted: %+v", membership, r)
		}
	}
}

func TestRuntimeMalformedCountersAndChangingLayout(t *testing.T) {
	for _, counter := range []string{"usage_usec -1\n", "usage_usec 1\nusage_usec 2\n", "usage_usec 18446744073709551616\n"} {
		f := runtimeFixture()
		f["sys/fs/cgroup/cpu.stat"] = &fstest.MapFile{Data: []byte(counter)}
		r := readRuntimeFiles(f)
		if r.CgroupCPUSeconds != nil || r.Reasons["cgroup_cpu_seconds"] == "" {
			t.Fatalf("invalid CPU counter: %+v", r)
		}
	}
	f := runtimeFixture()
	f["sys/fs/cgroup/memory.max"].Mode = fs.ModeSymlink
	r := readRuntimeFiles(f)
	if r.CgroupMemoryLimitBytes != nil {
		t.Fatal("symbolic link accepted")
	}
	r = readRuntimeFiles(&changingRuntimeFS{FS: runtimeFixture()})
	if r.CgroupCPUSeconds != nil || r.CgroupVersion != nil || r.Reasons["cgroup_layout"] != "changed_during_observation" {
		t.Fatalf("changed namespace retained: %+v", r)
	}
}

func runtimeV1Fixture() fstest.MapFS {
	f := runtimeFixture()
	f["proc/self/cgroup"] = &fstest.MapFile{Data: []byte("1:cpuset:/docker/a\n2:cpu,cpuacct:/docker/a\n3:memory:/docker/a\n")}
	f["proc/self/mountinfo"] = &fstest.MapFile{Data: []byte("1 0 0:1 /docker/a /sys/fs/cgroup/cpuset ro - cgroup cgroup rw,cpuset\n2 0 0:2 /docker/a /sys/fs/cgroup/cpu,cpuacct ro - cgroup cgroup rw,cpu,cpuacct\n3 0 0:3 /docker/a /sys/fs/cgroup/memory ro - cgroup cgroup rw,memory\n")}
	for key, value := range map[string]string{"cpuset/cpuset.effective_cpus": "0-1,3\n", "memory/memory.limit_in_bytes": "1048576\n", "memory/memory.usage_in_bytes": "524288\n", "cpu,cpuacct/cpuacct.usage": "1500000000\n", "cpu,cpuacct/cpu.stat": "nr_periods 1\nthrottled_time 250000000\n"} {
		f["sys/fs/cgroup/"+key] = &fstest.MapFile{Data: []byte(value)}
	}
	return f
}

func TestRuntimeV1NamespaceMappingAndUnits(t *testing.T) {
	r := readRuntimeFiles(runtimeV1Fixture())
	if r.CgroupVersion == nil || *r.CgroupVersion != "v1" || r.CgroupCPUSeconds == nil || *r.CgroupCPUSeconds != 1.5 || r.CgroupThrottledSeconds == nil || *r.CgroupThrottledSeconds != .25 || r.CgroupMemoryLimitBytes == nil || *r.CgroupMemoryLimitBytes != 1048576 || len(r.Reasons) != 0 {
		t.Fatalf("wrong v1 mapping/units: %+v", r)
	}
	f := runtimeV1Fixture()
	f["sys/fs/cgroup/memory/memory.limit_in_bytes"] = &fstest.MapFile{Data: []byte("9223372036854771712\n")}
	r = readRuntimeFiles(f)
	if r.CgroupMemoryLimitBytes != nil || r.Reasons["cgroup_memory_limit_bytes"] != "unlimited" {
		t.Fatalf("v1 sentinel interpreted as finite: %+v", r)
	}
}

func TestRuntimeV1RejectsUnsafeOrAmbiguousMapping(t *testing.T) {
	for _, replace := range []string{"/docker/a /sys/fs/cgroup/memory", "/foreign /sys/fs/cgroup/memory", "/docker/a /outside/memory", "/docker/../a /sys/fs/cgroup/memory"} {
		f := runtimeV1Fixture()
		line := "3 0 0:3 " + replace + " ro - cgroup cgroup rw,memory\n"
		f["proc/self/mountinfo"].Data = append(f["proc/self/mountinfo"].Data, []byte(line)...)
		r := readRuntimeFiles(f)
		if r.CgroupMemoryLimitBytes != nil || r.Reasons["cgroup_layout"] == "" {
			t.Fatalf("ambiguous/unsafe mapping accepted: %+v", r)
		}
	}
}

func TestRuntimeV2ForeignRootRejected(t *testing.T) {
	for _, root := range []string{"/foreign", "/.."} {
		f := runtimeFixture()
		f["proc/self/mountinfo"].Data = []byte("29 23 0:26 " + root + " /sys/fs/cgroup ro - cgroup2 cgroup rw\n")
		r := readRuntimeFiles(f)
		if r.CgroupVersion != nil || r.CgroupCPUSeconds != nil {
			t.Fatalf("foreign root accepted: %+v", r)
		}
	}
}

func TestRuntimeV1AncestorMappingDoesNotReadParentCounters(t *testing.T) {
	f := runtimeV1Fixture()
	f["proc/self/mountinfo"].Data = []byte(strings.ReplaceAll(string(f["proc/self/mountinfo"].Data), "/docker/a /sys", "/ /sys"))
	for _, name := range []string{"cpuset/cpuset.effective_cpus", "memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes", "cpu,cpuacct/cpuacct.usage", "cpu,cpuacct/cpu.stat"} {
		controller, file, _ := strings.Cut(name, "/")
		original := "sys/fs/cgroup/" + name
		f["sys/fs/cgroup/"+controller+"/docker/a/"+file] = f[original]
		f[original] = &fstest.MapFile{Data: []byte("0\n")}
	}
	r := readRuntimeFiles(f)
	if r.CgroupMemoryLimitBytes == nil || *r.CgroupMemoryLimitBytes != 1048576 || r.CgroupCPUSeconds == nil || *r.CgroupCPUSeconds != 1.5 || len(r.Reasons) != 0 {
		t.Fatalf("parent counters confused with current task: %+v", r)
	}
}
