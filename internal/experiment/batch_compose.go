package experiment

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
	"time"
)

// ComposeBatchOptions contains only deployment-wide inputs. Run identity and
// limits are supplied by the durable assignment, not by adapter defaults.
type ComposeBatchOptions struct {
	SourceRoot, AppImage, Context string
	Images                        ComposeImages
	AuxiliaryResources            ResourceConfig
	AppUID, AppGID                int
	AdminTimeout, DockerTimeout   time.Duration
	MonotonicReference            *MonotonicExecutableReference
}

// Validate checks deployment-wide syntax and bounds without daemon or file IO.
// Image existence, source proof and actual requested settings remain run gates.
func (o ComposeBatchOptions) Validate() error {
	if !runReferenceShape(o.MonotonicReference) {
		return ErrComposeRun
	}
	if !dockerContextName.MatchString(o.Context) || o.AdminTimeout <= 0 || o.AdminTimeout > 5*time.Second || o.DockerTimeout <= 0 || o.DockerTimeout > 5*time.Second || !dockerImageID.MatchString(o.AppImage) || !filepath.IsAbs(o.SourceRoot) || filepath.Clean(o.SourceRoot) != o.SourceRoot || strings.ContainsAny(o.SourceRoot, "\x00\r\n$") || o.AppUID < 1 || o.AppUID > 65535 || o.AppGID < 1 || o.AppGID > 65535 {
		return ErrComposeRun
	}
	for _, image := range []string{o.Images.Generator, o.Images.Prometheus, o.Images.Grafana} {
		if !composePinnedImage.MatchString(image) {
			return ErrComposeRun
		}
	}
	r := o.AuxiliaryResources
	if !validCPUSet(r.CPUs) || r.MemoryMB < 1 || r.MemoryMB > 1048576 || r.GOMAXPROCS < 1 || r.GOMAXPROCS > 4096 {
		return ErrComposeRun
	}
	return nil
}

// ComposeBatchInvoke owns a fresh Compose deployment per assignment. RunCompose
// joins the producer and teardown before returning, including on cancellation.
// A port bind race or any startup failure is returned without an adapter retry.
func ComposeBatchInvoke(o ComposeBatchOptions) BatchInvoke {
	if o.MonotonicReference != nil {
		reference := *o.MonotonicReference
		o.MonotonicReference = &reference
	}
	return func(parent context.Context, a BatchAssignment) (ComposeExecutionReceipt, error) {
		if err := parent.Err(); err != nil {
			return ComposeExecutionReceipt{}, err
		}
		if err := o.Validate(); err != nil {
			return ComposeExecutionReceipt{}, err
		}
		ports, release, err := ReserveComposePorts(a.Resolution.Config.Replicas.Count + 5)
		if err != nil {
			return ComposeExecutionReceipt{}, err
		}
		defer release()
		options, err := composeBatchRunOptions(a, o, ports)
		if err != nil {
			return ComposeExecutionReceipt{}, err
		}
		if err := release(); err != nil {
			return ComposeExecutionReceipt{}, err
		}
		ctx, cancel := context.WithTimeout(parent, time.Duration(a.Limits.RunTimeoutMS)*time.Millisecond)
		defer cancel()
		return RunCompose(ctx, a.Resolution, options)
	}
}

func composeBatchRunOptions(a BatchAssignment, o ComposeBatchOptions, ports []uint16) (ComposeRunOptions, error) {
	var result ComposeRunOptions
	l := a.Limits
	if o.Validate() != nil || a.RunID != a.Resolution.LoadPlan.RunID || l.RunTimeoutMS <= 0 || l.RunTimeoutMS > 900000 || l.CleanupTimeoutMS <= 0 || l.CleanupTimeoutMS > 300000 || l.ArtifactBudgetBytes < 64<<10 || l.ArtifactBudgetBytes > 1<<40 {
		return result, ErrComposeRun
	}
	r, err := validateComposeResolution(a.Resolution)
	if err != nil {
		return result, err
	}
	if r.MeasurementEndOffsetMS+r.LoadPlan.GracefulStopMS > l.RunTimeoutMS {
		return result, ErrComposeRun
	}
	n := r.Config.Replicas.Count
	if len(ports) != n+5 {
		return result, ErrComposeDeployment
	}
	d := ComposeDeploymentOptions{Project: a.Project, Directory: a.Directory, SourceRoot: o.SourceRoot, AppImage: o.AppImage, Images: o.Images, AuxiliaryResources: o.AuxiliaryResources, AppUID: o.AppUID, AppGID: o.AppGID, Lifetime: time.Duration(l.RunTimeoutMS) * time.Millisecond,
		ReplicaAdminPorts: append([]uint16(nil), ports[:n]...), RouterPort: ports[n], RouterAdminPort: ports[n+1], ClockPort: ports[n+2], PrometheusPort: ports[n+3], GrafanaPort: ports[n+4]}
	if o.MonotonicReference != nil {
		reference := *o.MonotonicReference
		d.MonotonicReference = &reference
	}
	if _, err := BuildComposeDeployment(r.Config, a.RunID, d); err != nil {
		return result, errors.Join(ErrComposeRun, err)
	}
	return ComposeRunOptions{Deployment: d, Context: o.Context, Purpose: "functional", ArtifactBudgetBytes: l.ArtifactBudgetBytes, AdminTimeout: o.AdminTimeout, DockerTimeout: o.DockerTimeout, CleanupTimeout: time.Duration(l.CleanupTimeoutMS) * time.Millisecond}, nil
}
