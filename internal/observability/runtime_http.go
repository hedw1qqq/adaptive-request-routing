package observability

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"io/fs"
	"math"
	"net/http"
	"os"
	"regexp"
	"runtime"
	"strings"
	"time"
	"unicode/utf8"
)

type RuntimeObserver struct {
	files                    fs.FS
	runID, component, bootID string
	gate                     chan struct{}
}

var runtimeBoot = regexp.MustCompile(`^[0-9a-f]{32}$`)

func validRuntimeID(value string) bool {
	return utf8.ValidString(value) && strings.TrimSpace(value) != "" && utf8.RuneCountInString(value) <= 64
}

type RuntimeRecord struct {
	SchemaVersion     int      `json:"schema_version"`
	ProtocolVersion   int      `json:"protocol_version"`
	Kind              string   `json:"kind"`
	RunID             string   `json:"run_id"`
	Component         string   `json:"component"`
	BootID            string   `json:"boot_id"`
	ObservedUTC       string   `json:"observed_utc"`
	ReadDurationNS    int64    `json:"read_duration_ns"`
	GoVersion         string   `json:"go_version"`
	GOOS              string   `json:"goos"`
	GOARCH            string   `json:"goarch"`
	GOMAXPROCS        int      `json:"gomaxprocs"`
	ProcessCPUSeconds *float64 `json:"process_cpu_seconds"`
	ResearchResults   bool     `json:"research_results"`
	RuntimeObservation
}

// NewRuntimeObserver binds the reader to a single process identity. Empty bootID
// generates a fresh identity for the router; replicas pass their physical boot.
func NewRuntimeObserver(runID, component, bootID string) (*RuntimeObserver, error) {
	if !validRuntimeID(runID) || !validRuntimeID(component) {
		return nil, runtimeError()
	}
	if bootID == "" {
		var b [16]byte
		if _, err := rand.Read(b[:]); err != nil {
			return nil, err
		}
		bootID = hex.EncodeToString(b[:])
	}
	if !runtimeBoot.MatchString(bootID) {
		return nil, runtimeError()
	}
	return &RuntimeObserver{files: os.DirFS("/"), runID: runID, component: component, bootID: bootID, gate: make(chan struct{}, 1)}, nil
}

func (o *RuntimeObserver) Handler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			w.Header().Set("Allow", "GET")
			http.Error(w, "method not allowed", 405)
			return
		}
		if r.Context().Err() != nil {
			http.Error(w, "runtime cancelled", 503)
			return
		}
		select {
		case o.gate <- struct{}{}:
			defer func() { <-o.gate }()
		default:
			http.Error(w, "runtime busy", 503)
			return
		}
		start := time.Now()
		values := readRuntimeFiles(o.files)
		cpu, err := processCPUSeconds()
		if err != nil || cpu == nil || math.IsNaN(*cpu) || math.IsInf(*cpu, 0) || *cpu < 0 {
			cpu = nil
			values.Reasons["process_cpu_seconds"] = "unavailable_or_invalid"
		}
		if runtime.GOOS != "linux" {
			values.Reasons["platform"] = "unsupported"
		}
		doc := RuntimeRecord{SchemaVersion: 1, ProtocolVersion: 2, Kind: "linux_runtime_observation", RunID: o.runID, Component: o.component, BootID: o.bootID,
			ObservedUTC: time.Now().UTC().Format(time.RFC3339Nano), ReadDurationNS: time.Since(start).Nanoseconds(), GoVersion: runtime.Version(), GOOS: runtime.GOOS, GOARCH: runtime.GOARCH,
			GOMAXPROCS: runtime.GOMAXPROCS(0), ProcessCPUSeconds: cpu, RuntimeObservation: values}
		b, err := json.Marshal(doc)
		if err != nil || len(b) > 32768 {
			http.Error(w, "runtime response invalid", 503)
			return
		}
		if r.Context().Err() != nil {
			http.Error(w, "runtime cancelled", 503)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write(append(b, '\n'))
	})
}
