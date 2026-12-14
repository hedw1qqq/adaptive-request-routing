package replica

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
func (p *Pool) writeError(w http.ResponseWriter, status int, code, requestID string) {
	id := p.config.ID
	var request *string
	if requestID != "" {
		request = &requestID
	}
	writeJSON(w, status, contracts.ErrorResponse{SchemaVersion: 1, ErrorCode: code, RequestID: request, ReplicaID: &id})
}
func readBody(w http.ResponseWriter, r *http.Request) ([]byte, int) {
	contentType, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || contentType != "application/json" {
		return nil, http.StatusBadRequest
	}
	data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
	if err != nil {
		var size *http.MaxBytesError
		if errors.As(err, &size) {
			return nil, http.StatusRequestEntityTooLarge
		}
		return nil, http.StatusBadRequest
	}
	return data, 0
}

// DataHandler serves only workload traffic; admin endpoints are not exposed here.
func DataHandler(p *Pool) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/work", func(w http.ResponseWriter, r *http.Request) {
		body, status := readBody(w, r)
		if status != 0 {
			code := "invalid_request"
			if status == 413 {
				code = "request_too_large"
			}
			p.writeError(w, status, code, "")
			return
		}
		var request contracts.WorkRequest
		if err := contracts.DecodeStrict(body, &request); err != nil || request.Validate() != nil {
			p.writeError(w, 400, "invalid_request", "")
			return
		}
		result, err := p.Do(r.Context(), request)
		if err != nil {
			switch {
			case errors.Is(err, ErrQueueFull):
				p.writeError(w, 503, "queue_full", request.RequestID)
			case errors.Is(err, ErrUnavailable):
				p.writeError(w, 503, "unavailable", request.RequestID)
			case errors.Is(err, ErrInjected):
				p.writeError(w, 500, "upstream_5xx", request.RequestID)
			case errors.Is(err, ErrInvalidRequest):
				p.writeError(w, 400, "invalid_request", request.RequestID)
			case errors.Is(err, context.DeadlineExceeded):
				p.writeError(w, 504, "deadline", request.RequestID)
			case errors.Is(err, context.Canceled):
				p.writeError(w, 502, "client_cancel", request.RequestID)
			default:
				p.writeError(w, 502, "internal_error", request.RequestID)
			}
			return
		}
		writeJSON(w, 200, contracts.WorkResponse{SchemaVersion: 1, RunID: request.RunID, RequestID: request.RequestID, ReplicaID: p.config.ID, Result: result.Value})
	})
	return mux
}

// AdminHandler handles readiness and idempotent control-plane state replacements.
func AdminHandler(p *Pool) http.Handler {
	mux := http.NewServeMux()
	if p.gate != nil {
		mux.HandleFunc("PUT /admin/research/v1/service", p.serviceControl)
	}
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) { _, _ = io.WriteString(w, "ok\n") })
	mux.HandleFunc("GET /admin/v1/boot", func(w http.ResponseWriter, r *http.Request) { writeJSON(w, 200, p.Boot()) })
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		if !p.Snapshot().Ready {
			w.WriteHeader(503)
			_, _ = io.WriteString(w, "not ready\n")
			return
		}
		_, _ = io.WriteString(w, "ready\n")
	})
	mux.HandleFunc("PUT /admin/v1/state", func(w http.ResponseWriter, r *http.Request) {
		body, status := readBody(w, r)
		if status != 0 {
			code := "invalid_request"
			if status == 413 {
				code = "request_too_large"
			}
			p.writeError(w, status, code, "")
			return
		}
		var state contracts.AdminState
		if err := contracts.DecodeStrict(body, &state); err != nil {
			p.writeError(w, 400, "invalid_request", "")
			return
		}
		response, err := p.Apply(state)
		if err != nil {
			switch {
			case errors.Is(err, ErrConflict):
				p.writeError(w, 409, "event_conflict", "")
			case errors.Is(err, ErrEventLimit):
				p.writeError(w, 503, "event_limit", "")
			case errors.Is(err, ErrUnavailable):
				p.writeError(w, 503, "unavailable", "")
			default:
				p.writeError(w, 400, "invalid_request", "")
			}
			return
		}
		writeJSON(w, 200, response)
	})
	return mux
}
