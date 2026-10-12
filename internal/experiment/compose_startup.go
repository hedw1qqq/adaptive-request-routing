package experiment

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os/exec"
	"strings"
	"time"
)

// composeStartupEvidence compares the entire diagnostic, including identity and
// runtime GOMAXPROCS. Strict parsing rejects duplicate keys and trailing data;
// equality rejects absent, extra and changed fields at every depth.
func composeStartupEvidence(logs string, c Config, run, service string) (json.RawMessage, error) {
	var startup any
	var id any
	var err error
	role, gomax := "router", c.Resources.Router.GOMAXPROCS
	if service == "router" {
		startup, err = c.RouterStartup(run)
	} else {
		startup, err = c.ReplicaStartup(run, service)
		role, gomax, id = "replica", c.Resources.Replica.GOMAXPROCS, service
	}
	if err != nil {
		return nil, err
	}
	want, err := json.Marshal(map[string]any{"schema_version": 1, "protocol_version": 2, "kind": "service_configuration", "role": role, "run_id": run, "replica_id": id, "gomaxprocs": gomax, "startup": startup})
	if err != nil {
		return nil, err
	}
	wanted, err := strictJSON(want)
	if err != nil {
		return nil, err
	}
	want, _ = json.Marshal(wanted)
	var evidence json.RawMessage
	for _, line := range strings.Split(logs, "\n") {
		body, ok := strings.CutPrefix(line, "ARR_SERVICE_CONFIG ")
		if !ok {
			continue
		}
		if evidence != nil {
			return nil, ErrComposeOwnership
		}
		value, err := strictJSON([]byte(body))
		if err != nil {
			return nil, errors.Join(ErrComposeOwnership, err)
		}
		actual, err := json.Marshal(value)
		if err != nil || !bytes.Equal(actual, want) {
			return nil, errors.Join(ErrComposeOwnership, err)
		}
		evidence = json.RawMessage(body)
	}
	if evidence == nil {
		return nil, ErrComposeOwnership
	}
	return evidence, nil
}

func (p *ComposeOwner) verifyStartup(ctx context.Context, c Config, a *runArtifacts) error {
	if !p.busy.CompareAndSwap(false, true) {
		return ErrDockerBusy
	}
	defer p.busy.Store(false)
	path, err := exec.LookPath("docker")
	if err != nil {
		return ErrDockerCommand
	}
	services := []string{"router"}
	for _, e := range c.Replicas.Endpoints {
		services = append(services, e.ID)
	}
	for _, service := range services {
		id := p.containers[service]
		state, err := p.inspectContainer(ctx, id)
		if err != nil || !state.Running {
			return errors.Join(ErrComposeOwnership, err)
		}
		readCtx, cancel := context.WithTimeout(ctx, p.opts.CommandTimeout)
		out, logs := &boundedDockerOutput{limit: MaxConfigBytes, cancel: cancel}, &boundedDockerOutput{limit: MaxConfigBytes, cancel: cancel}
		cmd := exec.CommandContext(readCtx, path, "--context", p.opts.Context, "logs", "--tail", "32", id)
		cmd.Stdout, cmd.Stderr, cmd.WaitDelay = out, logs, time.Second
		err = cmd.Run()
		cancel()
		if err != nil || out.overflow || logs.overflow {
			return errors.Join(ErrComposeOwnership, err)
		}
		evidence, err := composeStartupEvidence(logs.buffer.String(), c, p.opts.RunID, service)
		if err != nil {
			return err
		}
		if err := a.writeJSON("startup-observations.jsonl", evidence, true); err != nil {
			return err
		}
	}
	return nil
}
