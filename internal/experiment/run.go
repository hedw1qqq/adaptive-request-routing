package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"sync/atomic"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

var ErrNativeRun = errors.New("run: invalid native execution or lifecycle failure")

func LoadResolutionFile(path string) (LoadResolution, error) {
	return loadResolutionFile(path, validateNativeResolution)
}

func LoadComposeResolutionFile(path string) (LoadResolution, error) {
	r, err := loadResolutionFile(path, validateComposeResolution)
	if err != nil {
		return r, errors.Join(ErrComposeRun, err)
	}
	return r, nil
}

func loadResolutionFile(path string, validate func(LoadResolution) (LoadResolution, error)) (LoadResolution, error) {
	f, err := os.Open(path)
	if err != nil {
		return LoadResolution{}, err
	}
	defer f.Close()
	stat, err := f.Stat()
	if err != nil || !stat.Mode().IsRegular() || stat.Size() > MaxConfigBytes {
		return LoadResolution{}, ErrNativeRun
	}
	raw, err := io.ReadAll(io.LimitReader(f, MaxConfigBytes+1))
	if err != nil || len(raw) > MaxConfigBytes || !utf8.Valid(raw) {
		return LoadResolution{}, ErrNativeRun
	}
	v, err := strictJSON(raw)
	if err != nil {
		return LoadResolution{}, ErrNativeRun
	}
	m, ok := v.(map[string]any)
	if !ok || schemas.Validate("config", m["config"]) != nil || schemas.Validate("load-plan", m["load_plan"]) != nil {
		return LoadResolution{}, ErrNativeRun
	}
	var r LoadResolution
	if contracts.DecodeStrict(raw, &r) != nil {
		return r, ErrNativeRun
	}
	return validate(r)
}

type NativeRunOptions struct {
	Directory, Binary, Script string
	Targets                   []AdminTarget
	ArtifactBudgetBytes       int64
	AdminTimeout              time.Duration
	MonotonicReference        *MonotonicExecutableReference
}
type ExecutionReceipt struct {
	SchemaVersion                 int               `json:"schema_version"`
	ProtocolVersion               int               `json:"protocol_version"`
	Kind                          string            `json:"kind"`
	RunID                         string            `json:"run_id"`
	Status                        string            `json:"status"`
	StartUTC                      string            `json:"start_utc"`
	EndUTC                        string            `json:"end_utc"`
	ClientEvents                  int64             `json:"client_events"`
	EstimatedMeasurementOriginUTC *string           `json:"estimated_measurement_origin_utc"`
	MeasurementDurationMS         int64             `json:"measurement_duration_ms"`
	ObservedCompletionRelation    *string           `json:"observed_completion_relation"`
	MeasurementCompletionVerified bool              `json:"measurement_completion_verified"`
	FailureReason                 *string           `json:"failure_reason"`
	ArtifactSHA256                map[string]string `json:"artifact_sha256"`
	ArtifactIOSuccess             bool              `json:"artifact_io_success"`
	ResearchResults               bool              `json:"research_results"`
	H1Eligible                    bool              `json:"h1_eligible"`
	H2Eligible                    bool              `json:"h2_eligible"`
	PhysicalComplete              bool              `json:"physical_complete"`
	ResourceVerified              bool              `json:"resource_verified"`
	ClockSource                   string            `json:"clock_source,omitempty"`
}

func validateNativeResolution(r LoadResolution) (LoadResolution, error) {
	if r.MeasurementStartOffsetMS < 0 || r.MeasurementStartOffsetMS%1000 != 0 || r.LoadPlan.GracefulStopMS%1000 != 0 {
		return r, ErrNativeRun
	}
	raw, err := json.Marshal(r.Config)
	if err != nil {
		return r, err
	}
	c, err := DecodeConfig(raw, ".json")
	if err != nil {
		return r, err
	}
	expected, err := ResolveLoad(c, ResolveOptions{RunID: r.LoadPlan.RunID, Endpoint: r.LoadPlan.Endpoint, WarmupSeconds: int(r.MeasurementStartOffsetMS / 1000), DrainSeconds: int(r.LoadPlan.GracefulStopMS / 1000)})
	if err != nil {
		return r, err
	}
	got, _ := json.Marshal(r)
	want, _ := json.Marshal(expected)
	if !bytes.Equal(got, want) {
		return r, ErrNativeRun
	}
	for _, e := range c.Events {
		if e.Type != "state" {
			return r, ErrNativeRun
		}
	}
	return expected, nil
}

// RunNative performs one functional execution on caller-owned endpoints. It
// never creates/deletes app resources or returns scientific validity/seal.
func RunNative(parent context.Context, r LoadResolution, o NativeRunOptions) (receipt ExecutionReceipt, result error) {
	deadline, hasDeadline := parent.Deadline()
	if !hasDeadline || parent.Err() != nil || time.Until(deadline) > 15*time.Minute {
		return receipt, ErrNativeRun
	}
	r, err := validateNativeResolution(r)
	if err != nil {
		return receipt, errors.Join(ErrNativeRun, err)
	}
	o.MonotonicReference, err = copyRunReference(o.MonotonicReference)
	if err != nil {
		return receipt, err
	}
	if o.MonotonicReference != nil {
		binary, err := filepath.Abs(o.Binary)
		if err != nil || binary != o.MonotonicReference.Path {
			return receipt, ErrNativeRun
		}
	}
	if _, err := regularProducerPath(o.Script); err != nil {
		return receipt, err
	}
	if _, err := exec.LookPath(o.Binary); err != nil {
		return receipt, ErrNativeRun
	}
	controller, err := NewController(r.LoadPlan.RunID, o.Targets, ControlOptions{Timeout: o.AdminTimeout})
	if err != nil {
		return receipt, err
	}
	defer controller.Close()
	if len(o.Targets) != r.Config.Replicas.Count {
		return receipt, ErrNativeRun
	}
	for _, e := range r.Config.Replicas.Endpoints {
		if controller.origins[e.ID] == "" {
			return receipt, ErrNativeRun
		}
	}
	a, err := newRunArtifacts(o.Directory, o.ArtifactBudgetBytes)
	if err != nil {
		return receipt, err
	}
	var clients atomic.Int64
	receipt = ExecutionReceipt{SchemaVersion: 1, ProtocolVersion: 2, Kind: "native_functional_execution", RunID: r.LoadPlan.RunID, Status: "invalid", StartUTC: time.Now().UTC().Format(time.RFC3339Nano), MeasurementDurationMS: r.MeasurementEndOffsetMS - r.MeasurementStartOffsetMS}
	if o.MonotonicReference != nil {
		receipt.Kind = "native_monotonic_functional_execution"
		receipt.ClockSource = monotonicProducerSource
	}
	defer func() {
		hashes, closeErr := a.closePayloads()
		result = errors.Join(result, closeErr, parent.Err())
		receipt.ArtifactSHA256 = hashes
		receipt.ArtifactIOSuccess = closeErr == nil && !errors.Is(result, ErrRunArtifacts)
		receipt.ClientEvents = clients.Load()
		receipt.EndUTC = time.Now().UTC().Format(time.RFC3339Nano)
		if result == nil {
			receipt.Status = "completed"
		} else {
			reason := "execution_failed"
			if parent.Err() != nil {
				receipt.Status = "aborted"
				reason = "parent_canceled"
			} else if errors.Is(result, ErrRunArtifacts) {
				reason = "artifact_io"
			}
			receipt.FailureReason = &reason
		}
		if err := a.receipt(receipt); err != nil {
			result = errors.Join(result, err)
			receipt.Status = "invalid"
			receipt.ArtifactIOSuccess = false
			reason := "receipt_io"
			receipt.FailureReason = &reason
		}
	}()
	if err := enableRunReference(a, o.MonotonicReference); err != nil {
		return receipt, err
	}
	if o.MonotonicReference != nil {
		defer func() { result = errors.Join(result, o.MonotonicReference.Check()) }()
	}
	for _, item := range []struct {
		name  string
		value any
	}{{"resolution.json", r}, {"resolved-config.json", r.Config}, {"load-plan.json", r.LoadPlan}, {"admin-targets.json", append([]AdminTarget(nil), o.Targets...)}, {"k6-config.json", map[string]any{}}} {
		if err := a.writeJSON(item.name, item.value, true); err != nil {
			return receipt, err
		}
	}
	stdout, err := a.file("k6.stdout")
	if err != nil {
		return receipt, err
	}
	stderr, err := a.file("k6.stderr")
	if err != nil {
		return receipt, err
	}
	controller.options.Record = func(row TimelineEvent) error { return a.writeJSON("timeline.jsonl", row, true) }
	controller.options.RecordBinding = func(b ProducerBinding) error { return a.writeJSON("producer-binding.json", b, true) }
	controller.options.RecordMonotonicBinding = func(b MonotonicProducerBinding) error { return a.writeJSON("producer-monotonic-binding.json", b, true) }
	if err := nativeBootChecks(parent, controller, a); err != nil {
		return receipt, err
	}
	if _, err := controller.Initialize(parent, r.Config); err != nil {
		return receipt, err
	}
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	producer, err := StartNativeProducer(ctx, ProducerOptions{RunID: r.LoadPlan.RunID, Binary: o.Binary, Script: o.Script, LoadPlanPath: filepath.Join(a.directory, "load-plan.json"), ConfigPath: filepath.Join(a.directory, "k6-config.json"), Stdout: stdout, Stderr: stderr, MaxStdoutBytes: o.ArtifactBudgetBytes, MonotonicReference: o.MonotonicReference, Record: func(row ProducerRecord) error {
		name := "client-events.jsonl"
		durable := false
		switch row.Kind {
		case "anchor":
			name = "producer-anchor.json"
			durable = true
		case "summary":
			name = "generator-summary.json"
		case "monotonic_anchor":
			name = "producer-monotonic-anchor.json"
			durable = true
		case "monotonic_summary":
			name = "generator-summary.json"
		case "client":
		default:
			return ErrProducerOutput
		}
		if durable {
			if err := stdout.sync(); err != nil {
				return errors.Join(ErrRunArtifacts, err)
			}
		}
		f, err := a.file(name)
		if err != nil {
			return err
		}
		data := append(row.Payload, '\n')
		if _, err := f.Write(data); err != nil {
			return err
		}
		if durable {
			if err := f.sync(); err != nil {
				return errors.Join(ErrRunArtifacts, err)
			}
		}
		if row.Kind == "client" {
			clients.Add(1)
		}
		return nil
	}})
	if err != nil {
		return receipt, err
	}
	// Producer.Close runs before the artifact finalizer. No writer is disposed
	// while stdout/record callbacks or phase execution could still be active.
	defer producer.Close()
	executePhase, err := awaitRunPhase(ctx, producer, controller, producer.Clock(), o.MonotonicReference != nil, time.Duration(r.MeasurementStartOffsetMS)*time.Millisecond)
	if err != nil {
		_ = producer.Close()
		return receipt, err
	}
	phaseCtx, phaseCancel := context.WithCancel(ctx)
	defer phaseCancel()
	phases := make(chan runPhaseResult, 1)
	go func() {
		phases <- executePhase(phaseCtx)
	}()
	type producerResult struct {
		err      error
		observed time.Time
	}
	done := make(chan producerResult, 1)
	go func() {
		err := producer.Wait(context.Background())
		done <- producerResult{err, time.Now()}
	}()
	var phase runPhaseResult
	var completed producerResult
	select {
	case phase = <-phases:
		if phase.err != nil {
			cancel()
		}
		completed = <-done
	case completed = <-done:
		phaseCancel()
		phase = <-phases
	}
	_ = producer.Close()
	if !phase.anchor.Origin.IsZero() {
		origin := phase.anchor.Origin.UTC().Format(time.RFC3339Nano)
		receipt.EstimatedMeasurementOriginUTC = &origin
		relation := nativeCompletionRelation(phase.anchor.Origin, time.Duration(phase.width), time.Duration(receipt.MeasurementDurationMS)*time.Millisecond, completed.observed)
		receipt.ObservedCompletionRelation = &relation
	}
	result = errors.Join(phase.err, completed.err)
	return receipt, result
}

// The binding midpoint is an estimate, not an exact producer clock. A host
// observation after child/pipe/listener join is diagnostic only: normal k6 exit
// after its last arrival can precede the nominal end. It cannot verify actual
// measurement completion or turn a successful process into a failed execution.
func nativeCompletionRelation(origin time.Time, width, duration time.Duration, observed time.Time) string {
	lower := origin.Add(duration - width/2)
	upper := lower.Add(width)
	if observed.Before(lower) {
		return "before_conditional_lower"
	}
	if observed.After(upper) {
		return "after_conditional_upper"
	}
	return "inside_conditional_interval"
}

func nativeBootChecks(ctx context.Context, c *Controller, a *runArtifacts) error {
	ids := make([]string, 0, len(c.origins))
	for id := range c.origins {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		origin := c.origins[id]
		request, _ := http.NewRequestWithContext(ctx, http.MethodGet, origin+"/admin/v1/boot", nil)
		response, err := c.client.Do(request)
		if err != nil {
			return errors.Join(ErrNativeRun, err)
		}
		raw, readErr := io.ReadAll(io.LimitReader(response.Body, 4097))
		_ = response.Body.Close()
		media, _, mediaErr := mime.ParseMediaType(response.Header.Get("Content-Type"))
		var boot replica.Lifecycle
		if readErr != nil || len(raw) > 4096 || response.StatusCode != 200 || mediaErr != nil || media != "application/json" || !utf8.Valid(raw) || contracts.DecodeStrict(raw, &boot) != nil || boot.Validate() != nil || boot.Phase != "boot" || boot.RunID != c.runID || boot.ReplicaID != id {
			return ErrNativeRun
		}
		if id == "replica-4" {
			c.studyBoot = boot.BootID
		}
		if err := a.writeJSON("boot-observations.jsonl", boot, true); err != nil {
			return err
		}
		request, _ = http.NewRequestWithContext(ctx, http.MethodGet, origin+"/readyz", nil)
		response, err = c.client.Do(request)
		if err != nil {
			return errors.Join(ErrNativeRun, err)
		}
		raw, readErr = io.ReadAll(io.LimitReader(response.Body, 65))
		_ = response.Body.Close()
		if readErr != nil || response.StatusCode != 200 || !bytes.Equal(raw, []byte("ready\n")) {
			return ErrNativeRun
		}
	}
	return nil
}
