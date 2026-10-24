package experiment

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net"
	"net/http"
	"net/url"
	"path"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

const engineStatsBodyLimit = 64 << 10

var errEngineStatsNoObservation = errors.New("docker: stats read timestamp unavailable")

type engineStatsValues struct {
	ResponseID       *string           `json:"response_id"`
	ObservedUTC      string            `json:"observed_utc"`
	CPUSeconds       *float64          `json:"cpu_seconds"`
	ThrottledSeconds *float64          `json:"throttled_seconds"`
	MemoryUsageBytes *uint64           `json:"memory_usage_bytes"`
	MemoryLimitBytes *uint64           `json:"memory_limit_bytes"`
	Reasons          map[string]string `json:"reasons"`
}

func statsUint(root map[string]any, keys ...string) (*uint64, error) {
	var value any = root
	for _, key := range keys {
		if value == nil {
			return nil, nil
		}
		m, ok := value.(map[string]any)
		if !ok {
			return nil, ErrDockerOutput
		}
		value = m[key]
	}
	if value == nil {
		return nil, nil
	}
	n, ok := value.(json.Number)
	if !ok {
		return nil, ErrDockerOutput
	}
	u, e := strconv.ParseUint(string(n), 10, 64)
	if e != nil {
		return nil, ErrDockerOutput
	}
	return &u, nil
}

func statsObject(raw []byte) (map[string]any, error) {
	if len(raw) == 0 || len(raw) > engineStatsBodyLimit || !utf8.Valid(raw) {
		return nil, ErrDockerOutput
	}
	v, e := strictJSON(raw)
	if e != nil {
		return nil, ErrDockerOutput
	}
	m, ok := v.(map[string]any)
	if !ok {
		return nil, ErrDockerOutput
	}
	return m, nil
}

func decodeEngineStats(raw []byte, id string) (*engineStatsValues, error) {
	m, e := statsObject(raw)
	if e != nil {
		return nil, e
	}
	read, ok := m["read"].(string)
	stamp, stampErr := time.Parse(time.RFC3339Nano, read)
	if !ok || !validUTC(read) || stampErr != nil || !dockerFullID.MatchString(id) {
		return nil, ErrDockerOutput
	}
	d := &engineStatsValues{ObservedUTC: read, Reasons: map[string]string{}}
	if source := m["id"]; source != nil {
		actual, ok := source.(string)
		if !ok || actual != "" && actual != id {
			return nil, ErrDockerOutput
		}
		if actual != "" {
			d.ResponseID = &actual
		}
	}
	if d.ResponseID == nil {
		d.Reasons["response_id"] = "field_unavailable"
	}
	for _, field := range []struct {
		name string
		keys []string
		out  **float64
	}{{"cpu_seconds", []string{"cpu_stats", "cpu_usage", "total_usage"}, &d.CPUSeconds}, {"throttled_seconds", []string{"cpu_stats", "throttling_data", "throttled_time"}, &d.ThrottledSeconds}} {
		n, e := statsUint(m, field.keys...)
		if e != nil {
			return nil, e
		}
		if n == nil {
			d.Reasons[field.name] = "field_unavailable"
		} else {
			seconds := float64(*n) / 1e9
			*field.out = &seconds
		}
	}
	for _, field := range []struct {
		name, key string
		out       **uint64
	}{{"memory_usage_bytes", "usage", &d.MemoryUsageBytes}, {"memory_limit_bytes", "limit", &d.MemoryLimitBytes}} {
		n, e := statsUint(m, "memory_stats", field.key)
		if e != nil {
			return nil, e
		}
		if n == nil || field.key == "limit" && *n == 0 {
			d.Reasons[field.name] = "field_unavailable"
		} else {
			*field.out = n
		}
	}
	// A stopped container may return a well-typed stats object with zero read
	// time. Keep it unavailable; Read must still verify the lifecycle transition.
	if stamp.IsZero() {
		return nil, errors.Join(ErrDockerOutput, errEngineStatsNoObservation)
	}
	return d, nil
}

type engineStatsTarget struct {
	Component   string `json:"component"`
	ContainerID string `json:"container_id"`
	ImageID     string `json:"image_id"`
	Role        string `json:"role"`
}
type engineStatsRecord struct {
	SchemaVersion      int                `json:"schema_version"`
	ProtocolVersion    int                `json:"protocol_version"`
	Kind               string             `json:"kind"`
	RunID              string             `json:"run_id"`
	Project            string             `json:"project"`
	Context            string             `json:"context"`
	DaemonID           string             `json:"daemon_id"`
	EndpointSHA256     string             `json:"endpoint_sha256"`
	API                string             `json:"api"`
	ServerAPI          string             `json:"server_api"`
	MinimumAPI         string             `json:"minimum_api"`
	Target             engineStatsTarget  `json:"target"`
	ExpectedGeneration string             `json:"expected_generation"`
	Scope              string             `json:"scope"`
	RequestPath        string             `json:"request_path"`
	SentUTC            string             `json:"sent_utc"`
	ReceivedUTC        string             `json:"received_utc"`
	VerifiedUTC        string             `json:"verified_utc"`
	DurationNS         int64              `json:"duration_ns"`
	Before             *dockerInspection  `json:"container_before"`
	After              *dockerInspection  `json:"container_after"`
	Body               []byte             `json:"response_bytes_base64"`
	HTTPStatus         *int               `json:"http_status"`
	ContentType        *string            `json:"content_type"`
	Values             *engineStatsValues `json:"values"`
	Failure            *string            `json:"failure"`
	ResearchResults    bool               `json:"research_results"`
	RuntimeVerified    bool               `json:"runtime_verified"`
	ResourceVerified   bool               `json:"resource_verified"`
}
type engineStatsClient struct {
	daemon                *OwnedDocker
	api                   string
	serverAPI, minimumAPI string
	targets               map[string]engineStatsTarget
	http                  *http.Client
	transport             *http.Transport
}

var pipeStatsName = regexp.MustCompile(`^[A-Za-z0-9_.-]{1,128}$`)
var engineAPIVersion = regexp.MustCompile(`^1\.([0-9]{1,3})$`)

func statsEndpoint(endpoint string) (string, string, error) {
	if strings.HasPrefix(endpoint, "npipe:////./pipe/") {
		name := strings.TrimPrefix(endpoint, "npipe:////./pipe/")
		if !pipeStatsName.MatchString(name) || name == "." || name == ".." {
			return "", "", ErrDockerOwnership
		}
		return "npipe", `\\.\pipe\` + name, nil
	}
	u, e := url.Parse(endpoint)
	if e != nil || u.Scheme != "unix" || u.Host != "" || u.User != nil || u.RawPath != "" || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || !strings.HasPrefix(u.Path, "/") || path.Clean(u.Path) != u.Path || u.Path == "/" || len(u.Path) > 4096 || strings.ContainsAny(u.Path, "\x00\r\n") {
		return "", "", ErrDockerOwnership
	}
	return "unix", u.Path, nil
}

func newEngineStatsClient(ctx context.Context, d *OwnedDocker, targets []engineStatsTarget) (*engineStatsClient, error) {
	if d == nil {
		return nil, ErrDockerOwnership
	}
	network, address, e := statsEndpoint(d.endpoint)
	if e != nil {
		return nil, e
	}
	return newEngineStatsClientDial(ctx, d, targets, func(c context.Context) (net.Conn, error) { return dialEngineStats(c, network, address) })
}

func newEngineStatsClientDial(ctx context.Context, d *OwnedDocker, targets []engineStatsTarget, dial func(context.Context) (net.Conn, error)) (*engineStatsClient, error) {
	if ctx == nil || d == nil || dial == nil || len(targets) == 0 || len(targets) > 129 {
		return nil, ErrDockerOwnership
	}
	if _, _, e := statsEndpoint(d.endpoint); e != nil {
		return nil, e
	}
	c := &engineStatsClient{daemon: d, targets: map[string]engineStatsTarget{}}
	ids := map[string]bool{}
	for _, target := range targets {
		if !dockerServiceName.MatchString(target.Component) || !dockerFullID.MatchString(target.ContainerID) || !dockerImageID.MatchString(target.ImageID) || !dockerServiceName.MatchString(target.Role) || c.targets[target.Component].ContainerID != "" || ids[target.ContainerID] {
			return nil, ErrDockerOwnership
		}
		c.targets[target.Component] = target
		ids[target.ContainerID] = true
	}
	c.transport = &http.Transport{Proxy: nil, DisableKeepAlives: true, DisableCompression: true, MaxResponseHeaderBytes: 4096, ResponseHeaderTimeout: 5 * time.Second, DialContext: func(q context.Context, network, address string) (net.Conn, error) {
		if network != "tcp" || address != "docker:80" {
			return nil, ErrDockerOwnership
		}
		return dial(q)
	}}
	c.http = &http.Client{Transport: c.transport, Timeout: 5 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	closeOnError := func(e error) (*engineStatsClient, error) { c.Close(); return nil, e }
	query, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if e := d.verifyDaemon(query); e != nil {
		return closeOnError(e)
	}
	body, _, _, e := c.get(query, "/version")
	if e != nil {
		return closeOnError(e)
	}
	v, e := statsObject(body)
	if e != nil {
		return closeOnError(e)
	}
	max, _ := v["ApiVersion"].(string)
	min, _ := v["MinAPIVersion"].(string)
	a, b := engineAPIVersion.FindStringSubmatch(max), engineAPIVersion.FindStringSubmatch(min)
	if len(a) != 2 || len(b) != 2 || v["Os"] != "linux" || v["Arch"] != "amd64" {
		return closeOnError(ErrDockerOutput)
	}
	high, _ := strconv.Atoi(a[1])
	low, _ := strconv.Atoi(b[1])
	selected := high
	if selected > 51 {
		selected = 51
	}
	if low > high || selected < 44 || selected < low {
		return closeOnError(ErrDockerState)
	}
	c.api = "1." + strconv.Itoa(selected)
	c.serverAPI, c.minimumAPI = max, min
	if e := c.verifyAPI(query); e != nil {
		return closeOnError(e)
	}
	if e := d.verifyDaemon(query); e != nil {
		return closeOnError(e)
	}
	return c, nil
}

func (c *engineStatsClient) get(ctx context.Context, resource string) ([]byte, int, string, error) {
	allowed := resource == "/version" || c.api != "" && resource == "/v"+c.api+"/info"
	if c.api != "" {
		for _, t := range c.targets {
			if resource == "/v"+c.api+"/containers/"+t.ContainerID+"/stats?stream=false&one-shot=true" || resource == "/v"+c.api+"/containers/"+t.ContainerID+"/json" {
				allowed = true
				break
			}
		}
	}
	if !allowed {
		return nil, 0, "", ErrDockerOwnership
	}
	request, e := http.NewRequestWithContext(ctx, http.MethodGet, "http://docker"+resource, nil)
	if e != nil {
		return nil, 0, "", ErrDockerOutput
	}
	response, e := c.http.Do(request)
	if e != nil {
		return nil, 0, "", errors.Join(ErrDockerCommand, e)
	}
	defer response.Body.Close()
	body, e := io.ReadAll(io.LimitReader(response.Body, engineStatsBodyLimit+1))
	content := response.Header.Get("Content-Type")
	if e != nil {
		return body, response.StatusCode, content, errors.Join(ErrDockerOutput, e)
	}
	media, _, mediaErr := mime.ParseMediaType(content)
	if len(body) > engineStatsBodyLimit || response.StatusCode != 200 || mediaErr != nil || media != "application/json" {
		return body, response.StatusCode, content, ErrDockerOutput
	}
	return body, response.StatusCode, content, nil
}

func (c *engineStatsClient) verifyAPI(ctx context.Context) error {
	body, _, _, e := c.get(ctx, "/v"+c.api+"/info")
	if e != nil {
		return e
	}
	m, e := statsObject(body)
	if e != nil {
		return e
	}
	if m["ID"] != c.daemon.daemonID {
		return ErrDockerOwnership
	}
	return nil
}

func (c *engineStatsClient) snapshot(ctx context.Context, t engineStatsTarget, generation string) (dockerInspection, error) {
	s, e := c.inspect(ctx, &ownedDockerTarget{binding: DockerBinding{ContainerID: t.ContainerID}})
	if e != nil {
		return s, e
	}
	if s.ID != t.ContainerID || s.Service != t.Component || s.Role != t.Role || s.Project != c.daemon.project || s.RunID != c.daemon.runID || s.ImageID != t.ImageID || strings.ToLower(s.Oneoff) != "false" || s.RestartPolicy != "no" || s.RestartCount != 0 || s.Paused || s.Restarting {
		return s, ErrDockerOwnership
	}
	if (s.Status != "created" && s.Status != "running" && s.Status != "exited") || s.Running != (s.Status == "running") || !validUTC(s.StartedUTC) || !validUTC(s.FinishedUTC) || generation != "" && s.StartedUTC != generation || s.Running && (generation == "" || generation == "0001-01-01T00:00:00Z") {
		return s, ErrDockerState
	}
	return s, nil
}

func (c *engineStatsClient) record(component, generation string) engineStatsRecord {
	hash := sha256.Sum256([]byte(c.daemon.endpoint))
	r := engineStatsRecord{SchemaVersion: 1, ProtocolVersion: 2, Kind: "owned_engine_stats", RunID: c.daemon.runID, Project: c.daemon.project, Context: c.daemon.context, DaemonID: c.daemon.daemonID, EndpointSHA256: hex.EncodeToString(hash[:]), API: c.api, Target: c.targets[component], ExpectedGeneration: generation, Scope: "container_cgroup"}
	r.ServerAPI, r.MinimumAPI = c.serverAPI, c.minimumAPI
	return r
}

func (c *engineStatsClient) Read(ctx context.Context, component, generation string) (r engineStatsRecord, result error) {
	start := time.Now()
	r = c.record(component, generation)
	t, ok := c.targets[component]
	defer func() {
		r.VerifiedUTC = time.Now().UTC().Format(time.RFC3339Nano)
		r.DurationNS = time.Since(start).Nanoseconds()
		if result != nil {
			r.Values = nil
			why := "stats_read_failed"
			r.Failure = &why
		}
	}()
	if !ok || ctx == nil || generation != "" && !validUTC(generation) {
		return r, ErrDockerOwnership
	}
	query, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	before, e := c.snapshot(query, t, generation)
	if before.ID != "" {
		r.Before = &before
	}
	if e != nil {
		return r, e
	}
	if !before.Running {
		why := "not_running"
		r.Failure = &why
		return r, nil
	}
	if e := c.verifyAPI(query); e != nil {
		return r, e
	}
	r.SentUTC = time.Now().UTC().Format(time.RFC3339Nano)
	r.RequestPath = "/v" + c.api + "/containers/" + t.ContainerID + "/stats?stream=false&one-shot=true"
	body, status, content, e := c.get(query, r.RequestPath)
	r.ReceivedUTC = time.Now().UTC().Format(time.RFC3339Nano)
	r.Body = body
	if status != 0 {
		r.HTTPStatus = &status
		r.ContentType = &content
	}
	if e != nil {
		return r, e
	}
	values, parseErr := decodeEngineStats(body, t.ContainerID)
	noObservation := errors.Is(parseErr, errEngineStatsNoObservation)
	if parseErr != nil && !noObservation {
		return r, parseErr
	}
	if !noObservation {
		observed, _ := time.Parse(time.RFC3339Nano, values.ObservedUTC)
		started, _ := time.Parse(time.RFC3339Nano, before.StartedUTC)
		if observed.Before(started) {
			return r, ErrDockerState
		}
	}
	after, e := c.snapshot(query, t, generation)
	if after.ID != "" {
		r.After = &after
	}
	if e != nil {
		return r, e
	}
	if !after.Running || after.StartedUTC != before.StartedUTC {
		return r, ErrDockerState
	}
	if parseErr != nil {
		return r, parseErr
	}
	if e := c.verifyAPI(query); e != nil {
		return r, e
	}
	r.Values = values
	return r, nil
}
func (c *engineStatsClient) Close() { c.transport.CloseIdleConnections() }
