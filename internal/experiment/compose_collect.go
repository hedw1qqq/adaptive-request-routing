package experiment

import (
	"context"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"time"
)

type composeCancelWriter struct {
	target io.Writer
	cancel context.CancelFunc
	err    error // read only after exec.Cmd has joined its copying goroutine
}

func (w *composeCancelWriter) Write(b []byte) (int, error) {
	n, err := w.target.Write(b)
	if err == nil && n != len(b) {
		err = io.ErrShortWrite
	}
	if err != nil {
		w.err = errors.Join(w.err, ErrRunArtifacts, err)
		w.cancel()
	}
	return n, err
}

// collectCompose retains final logs before resource deletion. It is not the
// scientific reconciliation/seal; a missing shutdown remains visible in raw.
func (p *ComposeOwner) collectCompose(ctx context.Context, a *runArtifacts, requireRaw bool) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	if !p.claimed {
		return nil
	}
	if err := p.discover(ctx); err != nil {
		return err
	}
	services := make([]string, 0, len(p.containers))
	for service := range p.containers {
		services = append(services, service)
	}
	sort.Strings(services)
	path, err := exec.LookPath("docker")
	if err != nil {
		return ErrDockerCommand
	}
	var result error
	for _, service := range services {
		id := p.containers[service]
		s, err := p.inspectContainer(ctx, id)
		if err != nil {
			result = errors.Join(result, err)
			continue
		}
		if s.Running {
			stopCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
			_, err = p.daemon.invoke(stopCtx, []string{"--context", p.opts.Context, "container", "stop", "--timeout", "10", id})
			cancel()
			if err != nil {
				result = errors.Join(result, err)
				continue
			}
			s, err = p.inspectContainer(ctx, id)
			if err != nil || s.Running {
				result = errors.Join(result, ErrComposeOwnership, err)
				continue
			}
		}
		if service == "generator" {
			continue
		} // producer already preserved full stdout/summary.
		out, err := a.file(service + ".stdout")
		if err != nil {
			result = errors.Join(result, err)
			continue
		}
		logs, err := a.file(service + ".stderr")
		if err != nil {
			result = errors.Join(result, err)
			continue
		}
		readCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		cmd := exec.CommandContext(readCtx, path, "--context", p.opts.Context, "logs", id)
		stdout, stderr := &composeCancelWriter{target: out, cancel: cancel}, &composeCancelWriter{target: logs, cancel: cancel}
		cmd.Stdout, cmd.Stderr = stdout, stderr
		cmd.WaitDelay = time.Second
		err = errors.Join(cmd.Run(), stdout.err, stderr.err)
		cancel()
		if err != nil {
			result = errors.Join(result, ErrDockerCommand, err)
		}
	}
	return errors.Join(result, collectComposeRaw(a, requireRaw))
}

func collectComposeRaw(a *runArtifacts, required bool) error {
	var result error
	for _, name := range []string{"policy-traces.jsonl", "health-events.jsonl"} {
		path := filepath.Join(a.directory, "staging", name)
		stat, err := os.Lstat(path)
		if os.IsNotExist(err) && !required {
			continue
		}
		if err != nil {
			result = errors.Join(result, ErrRunArtifacts, err)
			continue
		}
		if !stat.Mode().IsRegular() {
			result = errors.Join(result, ErrRunArtifacts)
			continue
		}
		f, err := os.Open(path)
		if err != nil {
			result = errors.Join(result, ErrRunArtifacts, err)
			continue
		}
		out, err := a.file(name)
		if err == nil {
			_, err = io.Copy(out, f)
		}
		err = errors.Join(err, f.Close())
		if err != nil {
			result = errors.Join(result, ErrRunArtifacts, err)
		}
	}
	return result
}
