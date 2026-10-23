package experiment

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strconv"
	"time"
)

// No Config.Env, arbitrary labels, or original inspect body leaves this decoder.
func decodeAPIInspection(body []byte, port uint16) (dockerInspection, error) {
	bad := ErrDockerOutput
	m, err := statsObject(body)
	if err != nil {
		return dockerInspection{}, bad
	}
	object := func(parent map[string]any, key string) (map[string]any, bool) {
		v, ok := parent[key].(map[string]any)
		return v, ok
	}
	config, a := object(m, "Config")
	state, b := object(m, "State")
	host, c := object(m, "HostConfig")
	network, d := object(m, "NetworkSettings")
	if !a || !b || !c || !d {
		return dockerInspection{}, bad
	}
	labels, a := object(config, "Labels")
	restart, b := object(host, "RestartPolicy")
	if !a || !b {
		return dockerInspection{}, bad
	}
	var result dockerInspection
	for _, f := range []struct {
		parent map[string]any
		key    string
		out    *string
	}{
		{m, "Id", &result.ID}, {m, "Image", &result.ImageID}, {state, "Status", &result.Status},
		{state, "StartedAt", &result.StartedUTC}, {state, "FinishedAt", &result.FinishedUTC},
		{restart, "Name", &result.RestartPolicy}, {labels, "com.docker.compose.project", &result.Project},
		{labels, "com.docker.compose.service", &result.Service}, {labels, "io.arr.run-id", &result.RunID},
		{labels, "io.arr.role", &result.Role}, {labels, "com.docker.compose.oneoff", &result.Oneoff},
	} {
		v, ok := f.parent[f.key].(string)
		if !ok {
			return dockerInspection{}, bad
		}
		*f.out = v
	}
	for _, f := range []struct {
		key string
		out *bool
	}{{"Running", &result.Running}, {"Paused", &result.Paused}, {"Restarting", &result.Restarting}} {
		v, ok := state[f.key].(bool)
		if !ok {
			return dockerInspection{}, bad
		}
		*f.out = v
	}
	for _, f := range []struct {
		parent map[string]any
		key    string
		out    *int
	}{{state, "ExitCode", &result.ExitCode}, {m, "RestartCount", &result.RestartCount}} {
		v, ok := f.parent[f.key].(json.Number)
		if !ok {
			return dockerInspection{}, bad
		}
		n, e := strconv.Atoi(string(v))
		if e != nil {
			return dockerInspection{}, bad
		}
		*f.out = n
	}
	ports, ok := network["Ports"].(map[string]any)
	if !ok && network["Ports"] != nil {
		return dockerInspection{}, bad
	}
	if v := ports[strconv.Itoa(int(port))+"/tcp"]; v != nil {
		bindings, ok := v.([]any)
		if !ok {
			return dockerInspection{}, bad
		}
		for _, value := range bindings {
			entry, ok := value.(map[string]any)
			if !ok {
				return dockerInspection{}, bad
			}
			ip, a := entry["HostIp"].(string)
			number, b := entry["HostPort"].(string)
			if !a || !b {
				return dockerInspection{}, bad
			}
			result.AdminBindings = append(result.AdminBindings, DockerPortBinding{HostIP: ip, HostPort: number})
		}
	}
	return result, nil
}

type apiInspectionMetadata struct {
	InspectionTransport      string `json:"inspection_transport,omitempty"`
	InspectionAPI            string `json:"inspection_api,omitempty"`
	InspectionEndpointSHA256 string `json:"inspection_endpoint_sha256,omitempty"`
}

func (c *engineStatsClient) inspectionMetadata() apiInspectionMetadata {
	digest := sha256.Sum256([]byte(c.daemon.endpoint))
	return apiInspectionMetadata{"pinned_local_engine_api_v1", c.api, hex.EncodeToString(digest[:])}
}

func (c *engineStatsClient) inspect(ctx context.Context, target *ownedDockerTarget) (dockerInspection, error) {
	if ctx == nil || target == nil {
		return dockerInspection{}, ErrDockerOwnership
	}
	if err := ctx.Err(); err != nil {
		return dockerInspection{}, err
	}
	query, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	registered := false
	for _, t := range c.targets {
		if t.ContainerID == target.binding.ContainerID {
			registered = true
			break
		}
	}
	if !registered {
		return dockerInspection{}, ErrDockerOwnership
	}
	if err := c.verifyAPI(query); err != nil {
		return dockerInspection{}, err
	}
	body, _, _, err := c.get(query, "/v"+c.api+"/containers/"+target.binding.ContainerID+"/json")
	if err != nil {
		return dockerInspection{}, err
	}
	result, err := decodeAPIInspection(body, target.binding.AdminPort)
	if err != nil {
		return dockerInspection{}, err
	}
	if err := c.verifyAPI(query); err != nil {
		return dockerInspection{}, err
	}
	if result.ID != target.binding.ContainerID {
		return dockerInspection{}, ErrDockerOwnership
	}
	return result, nil
}
