package health

import (
	"context"
	"errors"
	"hash/fnv"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

type ProbeFunc func(context.Context, routing.ReplicaID) (bool, error)

// Phase uses no routing/workload/observation RNG state.
func (m *Manager) Phase(id routing.ReplicaID) time.Duration {
	h := fnv.New64a()
	_, _ = h.Write([]byte(id))
	value := h.Sum64() ^ m.config.Seed
	value ^= value >> 30
	value *= 0xbf58476d1ce4e5b9
	value ^= value >> 27
	value *= 0x94d049bb133111eb
	value ^= value >> 31
	return time.Duration(value % uint64(m.config.Interval))
}
func (m *Manager) Run(ctx context.Context, probe ProbeFunc) error {
	if probe == nil {
		return ErrConfig
	}
	m.mu.Lock()
	if m.closed {
		m.mu.Unlock()
		return routing.ErrClosed
	}
	if m.runStarted {
		m.mu.Unlock()
		return ErrRunStarted
	}
	m.runStarted = true
	workerCtx, stop := context.WithCancel(ctx)
	m.stopProbes = stop
	m.runDone = make(chan struct{})
	done := m.runDone
	ids := make([]routing.ReplicaID, len(m.rows))
	for i, row := range m.rows {
		ids[i] = row.state.ID
	}
	m.mu.Unlock()
	defer stop()
	defer close(done)
	results := make(chan error, len(ids))
	for _, id := range ids {
		go func(id routing.ReplicaID) { results <- m.probeLoop(workerCtx, id, probe) }(id)
	}
	var result error
	for range ids {
		if err := <-results; err != nil {
			result = errors.Join(result, err)
			stop()
		}
	}
	return result
}
func (m *Manager) probeLoop(ctx context.Context, id routing.ReplicaID, probe ProbeFunc) error {
	phase := time.NewTimer(m.Phase(id))
	defer phase.Stop()
	select {
	case <-ctx.Done():
		return nil
	case <-phase.C:
	}
	ticks := time.NewTicker(m.config.Interval)
	defer ticks.Stop()
	for {
		if ctx.Err() != nil {
			return nil
		}
		token, err := m.BeginProbe(id)
		if err != nil {
			if errors.Is(err, routing.ErrClosed) {
				return nil
			}
			return err
		}
		probeCtx, cancel := context.WithTimeout(ctx, m.config.Timeout)
		success, probeErr := probe(probeCtx, id)
		timingErr := probeCtx.Err()
		cancel()
		if ctx.Err() != nil {
			m.discardProbe(token)
			return nil
		}
		if err := m.FinishProbe(token, success && probeErr == nil && timingErr == nil); err != nil {
			return err
		}
		select {
		case <-ctx.Done():
			return nil
		case <-ticks.C:
		}
	}
}
func (m *Manager) discardProbe(token *Probe) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if e := m.byID[token.id]; e != nil && e.probe == token {
		e.probe = nil
	}
}

type HTTPProber struct {
	urls      map[routing.ReplicaID]string
	timeout   time.Duration
	transport *http.Transport
}

func NewHTTPProber(endpoints map[routing.ReplicaID]string, timeout time.Duration) (*HTTPProber, error) {
	if timeout <= 0 || len(endpoints) == 0 {
		return nil, ErrConfig
	}
	urls := make(map[routing.ReplicaID]string, len(endpoints))
	seen := make(map[string]bool, len(endpoints))
	for id, address := range endpoints {
		u, err := url.Parse(address)
		if err != nil || u.Scheme != "http" || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || u.Opaque != "" || strings.TrimSpace(string(id)) == "" {
			return nil, ErrConfig
		}
		base := strings.TrimRight(u.String(), "/")
		if seen[base] {
			return nil, ErrConfig
		}
		seen[base] = true
		urls[id] = base + "/readyz"
	}
	return &HTTPProber{urls: urls, timeout: timeout, transport: &http.Transport{DialContext: (&net.Dialer{Timeout: timeout}).DialContext, DisableKeepAlives: true, DisableCompression: true, MaxConnsPerHost: 1, MaxResponseHeaderBytes: 16384}}, nil
}
func (p *HTTPProber) Probe(ctx context.Context, id routing.ReplicaID) (bool, error) {
	address, ok := p.urls[id]
	if !ok {
		return false, routing.ErrUnknownReplica
	}
	ctx, cancel := context.WithTimeout(ctx, p.timeout)
	defer cancel()
	request, err := http.NewRequestWithContext(ctx, "GET", address, nil)
	if err != nil {
		return false, err
	}
	response, err := p.transport.RoundTrip(request)
	if err != nil {
		return false, err
	}
	data, err := io.ReadAll(io.LimitReader(response.Body, 4097))
	closeErr := response.Body.Close()
	if err != nil || closeErr != nil {
		return false, errors.Join(err, closeErr)
	}
	if len(data) > 4096 {
		return false, errors.New("health: oversized readiness response")
	}
	return response.StatusCode == 200, nil
}
func (p *HTTPProber) Close() { p.transport.CloseIdleConnections() }
