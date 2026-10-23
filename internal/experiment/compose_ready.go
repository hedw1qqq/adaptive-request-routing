package experiment

import (
	"bytes"
	"context"
	"errors"
	"io"
	"mime"
	"net/http"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

type composeRelayReady struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	RunID           string `json:"run_id"`
	Ready           bool   `json:"ready"`
}
type composeMonotonicRelayReady struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	RunID           string `json:"run_id"`
	Ready           bool   `json:"ready"`
	ClockSource     string `json:"clock_source"`
}

func (composeMonotonicRelayReady) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "run_id", "ready", "clock_source"}
}

func (composeRelayReady) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "run_id", "ready"}
}

// Readiness polls do not execute work or replay control commands. Ownership,
// boot checks and initialization ACKs remain separate coordinator prerequisites.
func waitComposeReadiness(ctx context.Context, targets []AdminTarget, router, relay, run, token string, mono ...bool) error {
	if len(mono) > 1 {
		return ErrComposeOwnership
	}
	monotonicSource := len(mono) == 1 && mono[0]
	if _, bounded := ctx.Deadline(); !bounded || ctx.Err() != nil || !validControlID(run) || !validRelayToken(token) {
		return ErrComposeOwnership
	}
	for _, origin := range []string{router, relay} {
		if _, err := controlOrigin(origin); err != nil {
			return err
		}
	}
	for _, target := range targets {
		if !validControlID(target.ID) {
			return ErrComposeOwnership
		}
		if _, err := controlOrigin(target.Origin); err != nil {
			return err
		}
	}
	transport := &http.Transport{Proxy: nil, DisableKeepAlives: true, MaxConnsPerHost: 1, ResponseHeaderTimeout: time.Second}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	poll := func(origin string, clock bool) error {
		path := "/readyz"
		if clock {
			path = "/relay/v1/ready"
		}
		for {
			request, err := http.NewRequestWithContext(ctx, http.MethodGet, origin+path, nil)
			if err != nil {
				return err
			}
			if clock {
				request.Header.Set("Authorization", "Bearer "+token)
			}
			response, err := client.Do(request)
			if err == nil {
				raw, readErr := io.ReadAll(io.LimitReader(response.Body, maxClockBytes+1))
				_ = response.Body.Close()
				if readErr != nil || len(raw) > maxClockBytes {
					return ErrComposeOwnership
				}
				if response.StatusCode == 200 {
					if !clock {
						if !bytes.Equal(raw, []byte("ready\n")) {
							return ErrComposeOwnership
						}
						return nil
					}
					media, _, mediaErr := mime.ParseMediaType(response.Header.Get("Content-Type"))
					var ready composeRelayReady
					if monotonicSource {
						var ready composeMonotonicRelayReady
						if mediaErr != nil || media != "application/json" || !utf8.Valid(raw) || contracts.DecodeStrict(raw, &ready) != nil || ready.SchemaVersion != 1 || ready.ProtocolVersion != 2 || ready.RunID != run || !ready.Ready || ready.ClockSource != monotonicProducerSource {
							return ErrComposeOwnership
						}
						return nil
					}
					if mediaErr != nil || media != "application/json" || !utf8.Valid(raw) || contracts.DecodeStrict(raw, &ready) != nil || ready.SchemaVersion != 1 || ready.ProtocolVersion != 2 || ready.RunID != run || !ready.Ready {
						return ErrComposeOwnership
					}
					return nil
				}
				if response.StatusCode != 503 {
					return ErrComposeOwnership
				}
			}
			timer := time.NewTimer(50 * time.Millisecond)
			select {
			case <-timer.C:
			case <-ctx.Done():
				timer.Stop()
				return errors.Join(ErrComposeOwnership, ctx.Err())
			}
		}
	}
	for _, target := range targets {
		if err := poll(target.Origin, false); err != nil {
			return err
		}
	}
	if err := poll(router, false); err != nil {
		return err
	}
	return poll(relay, true)
}
