//go:build windows

package experiment

import (
	"encoding/binary"
	"fmt"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

type memoryStatusEx struct {
	Length, MemoryLoad                                                                                   uint32
	TotalPhys, AvailPhys, TotalPageFile, AvailPageFile, TotalVirtual, AvailVirtual, AvailExtendedVirtual uint64
}

func observePlatformEnvironment(r *runnerEnvironment) {
	major, minor, build := windows.RtlGetNtVersionNumbers()
	if major != 0 {
		kernel := fmt.Sprintf("%d.%d.%d", major, minor, build)
		r.Kernel = &kernel
	} else {
		r.Reasons["kernel"] = "unavailable_or_invalid"
	}
	memory := memoryStatusEx{}
	memory.Length = uint32(unsafe.Sizeof(memory))
	proc := windows.NewLazySystemDLL("kernel32.dll").NewProc("GlobalMemoryStatusEx")
	if e := proc.Find(); e == nil {
		ok, _, _ := proc.Call(uintptr(unsafe.Pointer(&memory)))
		if ok != 0 && memory.TotalPhys > 0 {
			r.RAMBytes = &memory.TotalPhys
		}
	}
	if r.RAMBytes == nil {
		r.Reasons["ram_bytes"] = "unavailable_or_invalid"
	}
	key, e := registry.OpenKey(registry.LOCAL_MACHINE, `HARDWARE\DESCRIPTION\System\CentralProcessor\0`, registry.QUERY_VALUE)
	if e == nil {
		defer key.Close()
		buf := make([]byte, 1024)
		n, kind, e := key.GetValue("ProcessorNameString", buf)
		if e == nil && kind == registry.SZ && n >= 2 && n <= len(buf) && n%2 == 0 {
			words := make([]uint16, n/2)
			for i := range words {
				words[i] = binary.LittleEndian.Uint16(buf[2*i:])
			}
			model := strings.TrimSpace(windows.UTF16ToString(words))
			if environmentText(model, 512, false) {
				r.CPUModel = &model
			}
		}
	}
	if r.CPUModel == nil {
		r.Reasons["cpu_model"] = "unavailable_or_invalid"
	}
}
