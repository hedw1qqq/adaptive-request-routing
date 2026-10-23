package experiment

import (
	"encoding/json"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

// Decode only the configured mode. Normalization is private state for matching;
// transport always retains original bytes, never converts ns to Unix ms.
func decodeRelayProbe(raw []byte, run string, mono bool) (relayProbe, error) {
	var p relayProbe
	if !mono {
		if contracts.DecodeStrict(raw, &p) != nil || !p.valid(run) {
			return p, ErrClockRelay
		}
		return p, nil
	}
	if !utf8.Valid(raw) {
		return p, ErrClockRelay
	}
	v, err := strictJSON(raw)
	if err != nil || schemas.Validate("producer-monotonic-probe", v) != nil {
		return p, ErrClockRelay
	}
	m := v.(map[string]any)
	sent, err := m["sent_source_ns"].(json.Number).Int64()
	if err != nil || m["run_id"] != run {
		return p, ErrClockRelay
	}
	return relayProbe{SchemaVersion: 1, ProtocolVersion: 2, RunID: run, ProbeID: m["probe_id"].(string), epoch: m["epoch_id"].(string), sentNS: sent}, nil
}

func decodeRelayACK(raw []byte, mono bool) (relayACK, error) {
	var ack relayACK
	if !mono {
		if contracts.DecodeStrict(raw, &ack) != nil {
			return ack, ErrClockRelay
		}
		return ack, nil
	}
	if !utf8.Valid(raw) {
		return ack, ErrClockRelay
	}
	v, err := strictJSON(raw)
	if err != nil || schemas.Validate("producer-monotonic-ack", v) != nil {
		return ack, ErrClockRelay
	}
	m := v.(map[string]any)
	sent, err := m["sent_source_ns"].(json.Number).Int64()
	if err != nil {
		return ack, ErrClockRelay
	}
	return relayACK{SchemaVersion: 1, ProtocolVersion: 2, RunID: m["run_id"].(string), ProbeID: m["probe_id"].(string), Acknowledged: true, epoch: m["epoch_id"].(string), sentNS: sent}, nil
}
