package experiment

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync/atomic"
	"time"
)

var ErrComposeRun = errors.New("compose: invalid or incomplete execution")

type ComposeRunOptions struct {
	Deployment                                  ComposeDeploymentOptions
	Context, Purpose                            string
	ArtifactBudgetBytes                         int64
	AdminTimeout, DockerTimeout, CleanupTimeout time.Duration
}
type ComposeExecutionReceipt struct {
	ExecutionReceipt
	Project                  string `json:"project"`
	CleanupVerified          bool   `json:"cleanup_verified"`
	SettingsRequestsVerified bool   `json:"settings_requests_verified"`
	ReadinessVerified        bool   `json:"readiness_verified"`
	SourceVerified           bool   `json:"source_verified"`
}

func validateComposeResolution(r LoadResolution) (LoadResolution, error) {
	if r.MeasurementStartOffsetMS < 0 || r.MeasurementStartOffsetMS%1000 != 0 || r.LoadPlan.GracefulStopMS%1000 != 0 || r.LoadPlan.Endpoint != "http://router:8080/v1/work" {
		return r, ErrComposeRun
	}
	raw, err := json.Marshal(r.Config)
	if err != nil {
		return r, err
	}
	c, err := DecodeConfig(raw, ".json")
	if err != nil {
		return r, err
	}
	want, err := ResolveLoad(c, ResolveOptions{RunID: r.LoadPlan.RunID, Endpoint: r.LoadPlan.Endpoint, WarmupSeconds: int(r.MeasurementStartOffsetMS / 1000), DrainSeconds: int(r.LoadPlan.GracefulStopMS / 1000)})
	if err != nil {
		return r, err
	}
	gotBytes, _ := json.Marshal(r)
	wantBytes, _ := json.Marshal(want)
	if !bytes.Equal(gotBytes, wantBytes) {
		return r, ErrComposeRun
	}
	return want, nil
}

// RunCompose performs one bounded owned execution. Functional receipt is not a
// T15 seal or permission for confirmatory study. Process events are not filtered.
func RunCompose(parent context.Context, r LoadResolution, o ComposeRunOptions) (receipt ComposeExecutionReceipt, result error) {
	deadline, bounded := parent.Deadline()
	if !bounded || parent.Err() != nil || time.Until(deadline) > 15*time.Minute || o.Purpose != "functional" || !dockerContextName.MatchString(o.Context) || o.ArtifactBudgetBytes < 64<<10 || o.ArtifactBudgetBytes > 1<<40 || o.AdminTimeout <= 0 || o.AdminTimeout > 5*time.Second || o.DockerTimeout <= 0 || o.DockerTimeout > 5*time.Second || o.CleanupTimeout <= 0 || o.CleanupTimeout > 5*time.Minute {
		return receipt, ErrComposeRun
	}
	if o.Deployment.StudyCPause && r.MeasurementEndOffsetMS-r.MeasurementStartOffsetMS != 180000 {
		return receipt, ErrComposeRun
	}
	r, err := validateComposeResolution(r)
	if err != nil {
		return receipt, err
	}
	o.Deployment.MonotonicReference, err = copyRunReference(o.Deployment.MonotonicReference)
	if err != nil {
		return receipt, err
	}
	d, err := BuildComposeDeployment(r.Config, r.LoadPlan.RunID, o.Deployment)
	if err != nil {
		return receipt, err
	}
	if _, err := regularProducerPath(filepath.Join(o.Deployment.SourceRoot, "load", "workload.mjs")); err != nil {
		return receipt, err
	}
	a, err := newComposeRunArtifacts(o.Deployment.Directory, o.ArtifactBudgetBytes, r.Config.Replicas.Count)
	if err != nil {
		return receipt, err
	}
	for _, name := range []string{"compose.json", "prometheus.json", "ownership.jsonl", "settings.json", "startup-observations.jsonl", "generator-states.jsonl", "router.stdout", "router.stderr", "clock-relay.stdout", "clock-relay.stderr", "prometheus.stdout", "prometheus.stderr", "grafana.stdout", "grafana.stderr", "policy-traces.jsonl", "health-events.jsonl", "runtime-collection.json", "runtime-probes.jsonl", "resource-samples.jsonl", "runtime-summary.json"} {
		a.allowed[name] = true
	}
	if o.Deployment.StudyCPause {
		a.allowed["service-control.jsonl"] = true
	}
	for _, e := range r.Config.Replicas.Endpoints {
		a.allowed[e.ID+".stdout"] = true
		a.allowed[e.ID+".stderr"] = true
	}
	var clients atomic.Int64
	for _, name := range []string{"engine-collection.json", "engine-probes.jsonl", "engine-resource-samples.jsonl", "engine-summary.json", "producer-clock-origin.json"} {
		a.allowed[name] = true
	}
	runStarted := time.Now()
	receipt = ComposeExecutionReceipt{ExecutionReceipt: ExecutionReceipt{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_compose_functional_execution", RunID: r.LoadPlan.RunID, Status: "invalid", StartUTC: runStarted.UTC().Format(time.RFC3339Nano), MeasurementDurationMS: r.MeasurementEndOffsetMS - r.MeasurementStartOffsetMS}, Project: o.Deployment.Project}
	if o.Deployment.MonotonicReference != nil {
		receipt.Kind = "owned_compose_monotonic_functional_execution"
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
			}
			receipt.FailureReason = &reason
		}
		if err := a.receipt(receipt); err != nil {
			result = errors.Join(result, err)
			receipt.Status = "invalid"
			receipt.ArtifactIOSuccess = false
		}
	}()
	if err := enableRunReference(a, o.Deployment.MonotonicReference); err != nil {
		return receipt, err
	}
	if o.Deployment.MonotonicReference != nil {
		defer func() { result = errors.Join(result, o.Deployment.MonotonicReference.Check()) }()
	}
	for _, item := range []struct {
		name  string
		value any
	}{{"resolution.json", r}, {"resolved-config.json", r.Config}, {"load-plan.json", r.LoadPlan}, {"admin-targets.json", d.Targets}, {"k6-config.json", map[string]any{}}, {"compose.json", json.RawMessage(d.JSON)}, {"prometheus.json", json.RawMessage(d.PrometheusJSON)}} {
		if err := a.writeJSON(item.name, item.value, true); err != nil {
			return receipt, err
		}
	}
	if err := prepareComposeInput(a, r, d.PrometheusJSON); err != nil {
		return receipt, err
	}
	inputs, err := prepareComposeGenerator(a, o.Deployment.SourceRoot, o.Deployment.MonotonicReference != nil)
	if err != nil {
		return receipt, err
	}
	defer func() { result = errors.Join(result, verifyComposeGenerator(a, inputs)) }()
	runnerPath, runnerBefore, err := captureComposeRunner(a, r.LoadPlan.RunID)
	if err != nil {
		return receipt, err
	}
	defer func() { result = errors.Join(result, verifyComposeRunner(a, runnerPath, runnerBefore)) }()
	var tokenBytes [32]byte
	if _, err := rand.Read(tokenBytes[:]); err != nil {
		return receipt, err
	}
	token := hex.EncodeToString(tokenBytes[:])
	owner, err := NewComposeOwner(parent, r.Config, ComposeOwnerOptions{Context: o.Context, RunID: r.LoadPlan.RunID, Deployment: o.Deployment, CommandTimeout: o.DockerTimeout, Record: func(row ComposeOwnership) error { return a.writeJSON("ownership.jsonl", row, true) }}, token)
	if err != nil {
		return receipt, fmt.Errorf("compose owner preflight: %w", err)
	}
	defer func() {
		collectErr, cleanupErr := composeTeardown(o.CleanupTimeout, func(ctx context.Context) error {
			environmentErr := captureEnvironment(ctx, owner, a, "after")
			return errors.Join(environmentErr, owner.collectCompose(ctx, a, receipt.ReadinessVerified))
		}, owner.Cleanup)
		receipt.CleanupVerified = cleanupErr == nil
		result = errors.Join(result, collectErr, cleanupErr)
	}()
	if err := owner.Create(parent); err != nil {
		return receipt, fmt.Errorf("compose create: %w", err)
	}
	var settings []ComposeSettingsSnapshot
	for service := range owner.expected {
		s, err := owner.VerifySettings(parent, service)
		if err != nil {
			return receipt, fmt.Errorf("compose settings %s: %w", service, err)
		}
		settings = append(settings, s)
	}
	if err := a.writeJSON("settings.json", settings, true); err != nil {
		return receipt, err
	}
	receipt.SettingsRequestsVerified = true
	for _, e := range r.Config.Replicas.Endpoints {
		if err := owner.Start(parent, e.ID); err != nil {
			return receipt, fmt.Errorf("compose start %s: %w", e.ID, err)
		}
	}
	for _, service := range []string{"router", "clock-relay", "prometheus", "grafana"} {
		if err := owner.Start(parent, service); err != nil {
			return receipt, fmt.Errorf("compose start %s: %w", service, err)
		}
	}
	if err := waitComposeReadiness(parent, d.Targets, d.RouterAdminOrigin, d.ClockOrigin, r.LoadPlan.RunID, token, o.Deployment.MonotonicReference != nil); err != nil {
		return receipt, fmt.Errorf("compose readiness: %w", err)
	}
	receipt.ReadinessVerified = true
	if err := owner.verifyStartup(parent, r.Config, a); err != nil {
		return receipt, fmt.Errorf("compose startup diagnostic: %w", err)
	}
	var bindings []DockerBinding
	for i, e := range r.Config.Replicas.Endpoints {
		id, err := owner.ContainerID(e.ID)
		if err != nil {
			return receipt, err
		}
		bindings = append(bindings, DockerBinding{Target: e.ID, Service: e.ID, ContainerID: id, AdminOrigin: d.Targets[i].Origin, AdminPort: 9081})
	}
	processes, err := NewOwnedDocker(parent, DockerOptions{Context: o.Context, Project: o.Deployment.Project, RunID: r.LoadPlan.RunID, Bindings: bindings, CommandTimeout: o.DockerTimeout})
	if err != nil {
		return receipt, fmt.Errorf("compose process adapter: %w", err)
	}
	if err := owner.bindProcesses(processes); err != nil {
		return receipt, fmt.Errorf("compose process binding: %w", err)
	}
	controller, err := NewController(r.LoadPlan.RunID, d.Targets, ControlOptions{Timeout: o.AdminTimeout, ProcessTimeout: 45 * time.Second, Processes: processes, Record: func(row TimelineEvent) error { return a.writeJSON("timeline.jsonl", row, true) }, RecordBinding: func(row ProducerBinding) error { return a.writeJSON("producer-binding.json", row, true) }})
	if err != nil {
		return receipt, err
	}
	defer controller.Close()
	controller.options.RecordMonotonicBinding = func(row MonotonicProducerBinding) error {
		return a.writeJSON("producer-monotonic-binding.json", row, true)
	}
	if err := nativeBootChecks(parent, controller, a); err != nil {
		return receipt, err
	}
	if _, err := controller.Initialize(parent, r.Config); err != nil {
		return receipt, err
	}
	stdout, err := a.file("k6.stdout")
	if err != nil {
		return receipt, err
	}
	stderr, err := a.file("k6.stderr")
	if err != nil {
		return receipt, err
	}
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	if err := captureEnvironment(ctx, owner, a, "before"); err != nil {
		return receipt, err
	}
	runtimeSampler, closeRuntimeHTTP, err := startComposeRuntime(ctx, owner, r.Config, a, runStarted, o.AdminTimeout, cancel)
	if err != nil {
		return receipt, err
	}
	defer func() { result = errors.Join(result, runtimeSampler.Close()); closeRuntimeHTTP() }()
	engineSampler, generatorState, closeEngine, err := startComposeEngineRuntime(ctx, owner, r.Config, a, runStarted, cancel)
	if err != nil {
		return receipt, err
	}
	defer func() { result = errors.Join(result, engineSampler.Close()); closeEngine() }()
	launch := time.Now()
	var clock *ProducerClock
	if o.Deployment.MonotonicReference != nil {
		clock, err = NewMonotonicProducerClock(r.LoadPlan.RunID, launch)
	} else {
		clock, err = NewProducerClock(r.LoadPlan.RunID, launch)
	}
	if err != nil {
		return receipt, err
	}
	if err := a.writeJSON("producer-clock-origin.json", map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "producer_clock_origin", "run_id": r.LoadPlan.RunID, "receipt_origin_utc": receipt.StartUTC, "host_launch_utc": launch.UTC().Format(time.RFC3339Nano), "launch_offset_ns": launch.Sub(runStarted).Nanoseconds(), "research_results": false}, true); err != nil {
		return receipt, err
	}
	forward := make(chan error, 1)
	go func() {
		err := RunClockForwarder(ctx, d.ClockOrigin, r.LoadPlan.RunID, token, clock)
		if err != nil {
			cancel()
		}
		forward <- err
	}()
	generatorID, err := owner.ContainerID("generator")
	if err != nil {
		cancel()
		<-forward
		return receipt, err
	}
	generatorState.Store(&engineGeneratorState{busy: true})
	clockSource := ""
	if o.Deployment.MonotonicReference != nil {
		clockSource = monotonicProducerSource
	}
	producer, err := StartDockerProducer(ctx, DockerProducerOptions{Context: o.Context, Project: o.Deployment.Project, RunID: r.LoadPlan.RunID, ContainerID: generatorID, ImageID: owner.expected["generator"], CommandTimeout: o.DockerTimeout, MaxStdoutBytes: o.ArtifactBudgetBytes, Stdout: stdout, Stderr: stderr, ClockSource: clockSource, RecordState: func(row DockerGeneratorSnapshot) error { return a.writeJSON("generator-states.jsonl", row, true) }, Record: func(row ProducerRecord) error {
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
		if _, err = f.Write(append(bytes.Clone(row.Payload), '\n')); err != nil {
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
		cancel()
		return receipt, errors.Join(err, <-forward)
	}
	defer producer.Close()
	generatorState.Store(&engineGeneratorState{generation: producer.generation})
	owner.generations["generator"] = producer.generation
	executePhase, err := awaitRunPhase(ctx, producer, controller, clock, o.Deployment.MonotonicReference != nil, time.Duration(r.MeasurementStartOffsetMS)*time.Millisecond)
	if err != nil {
		cancel()
		_ = producer.Close()
		return receipt, errors.Join(err, <-forward)
	}
	if err := <-forward; err != nil {
		cancel()
		_ = producer.Close()
		return receipt, err
	}
	phases := make(chan runPhaseResult, 1)
	phaseCtx, phaseCancel := context.WithCancel(ctx)
	defer phaseCancel()
	go func() {
		result := executePhase(phaseCtx)
		if result.err == nil && o.Deployment.StudyCPause {
			result.err = controller.studyPause(phaseCtx, result, a)
		}
		phases <- result
	}()
	done := make(chan error, 1)
	go func() { done <- producer.Wait(context.Background()) }()
	var phase runPhaseResult
	var producerErr error
	select {
	case phase = <-phases:
		if phase.err != nil {
			cancel()
		}
		producerErr = <-done
	case producerErr = <-done:
		phaseCancel()
		phase = <-phases
	}
	closeErr := producer.Close()
	if !phase.anchor.Origin.IsZero() {
		origin := phase.anchor.Origin.UTC().Format(time.RFC3339Nano)
		receipt.EstimatedMeasurementOriginUTC = &origin
		relation := nativeCompletionRelation(phase.anchor.Origin, time.Duration(phase.width), time.Duration(receipt.MeasurementDurationMS)*time.Millisecond, time.Now())
		receipt.ObservedCompletionRelation = &relation
	}
	return receipt, errors.Join(phase.err, producerErr, closeErr)
}

// Each stage has its own bounded budget; a stuck collector cannot consume the
// deletion stage's time. Both remain independent of the canceled parent.
func composeTeardown(timeout time.Duration, collect, cleanup func(context.Context) error) (error, error) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	collectErr := collect(ctx)
	cancel()
	ctx, cancel = context.WithTimeout(context.Background(), timeout)
	defer cancel()
	return collectErr, cleanup(ctx)
}

func prepareComposeInput(a *runArtifacts, r LoadResolution, prometheusJSON []byte) error {
	input := filepath.Join(a.directory, "input")
	staging := filepath.Join(a.directory, "staging")
	if err := os.Mkdir(input, 0755); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Chmod(input, 0755); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Mkdir(staging, 0777); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Chmod(staging, 0777); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	for name, value := range map[string]any{"resolved-config.json": r.Config, "load-plan.json": r.LoadPlan, "k6-config.json": map[string]any{}, "prometheus.json": json.RawMessage(prometheusJSON)} {
		raw, err := json.Marshal(value)
		if err != nil {
			return err
		}
		if err := os.WriteFile(filepath.Join(input, name), raw, 0644); err != nil {
			return errors.Join(ErrRunArtifacts, err)
		}
		// These non-secret copies must be readable by distinct container UIDs,
		// including on hosts with umask077. Private hashed payloads stay0600.
		if err := os.Chmod(filepath.Join(input, name), 0644); err != nil {
			return errors.Join(ErrRunArtifacts, err)
		}
	}
	return nil
}
