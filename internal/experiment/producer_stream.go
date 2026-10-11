package experiment

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

var ErrProducerOutput = errors.New("producer: invalid or oversized observation")

// ProducerRecord is independently owned. Recorders must bound their IO; no
// network calls or locks spanning controller operations belong in a recorder.
type ProducerRecord struct {
	Kind    string
	Payload []byte
	Receipt time.Time
}
type ProducerObservation struct {
	Source  ProducerAnchor
	Receipt time.Time
}

type producerStream struct {
	runID                   string
	limit, bytes            int64
	raw                     io.Writer
	record                  func(ProducerRecord) error
	cancel                  func()
	pending                 []byte
	anchor                  chan ProducerObservation
	seenAnchor, seenSummary bool
	clients                 int64
	err                     error
	receipt                 time.Time
}

func newProducerStream(id string, limit int64, raw io.Writer, record func(ProducerRecord) error, cancel func()) *producerStream {
	return &producerStream{runID: id, limit: limit, raw: raw, record: record, cancel: cancel, anchor: make(chan ProducerObservation, 1)}
}
func (s *producerStream) fail(err error) error {
	if s.err == nil {
		s.err = errors.Join(ErrProducerOutput, err)
		s.cancel()
	}
	return s.err
}
func (s *producerStream) Write(p []byte) (int, error) {
	// Timestamp the bytes before artifact IO; disk delay is not source receipt.
	s.receipt = time.Now()
	if s.err != nil {
		return 0, s.err
	}
	if int64(len(p)) > s.limit-s.bytes {
		return 0, s.fail(ErrProducerOutput)
	}
	n, err := s.raw.Write(p)
	s.bytes += int64(n)
	if err != nil {
		return n, s.fail(err)
	}
	if n != len(p) {
		return n, s.fail(io.ErrShortWrite)
	}
	remaining := p
	for len(remaining) > 0 {
		end := bytes.IndexByte(remaining, '\n')
		if end < 0 {
			end = len(remaining)
		}
		if len(s.pending)+end > 64<<10 {
			return 0, s.fail(ErrProducerOutput)
		}
		s.pending = append(s.pending, remaining[:end]...)
		if end == len(remaining) {
			break
		}
		if err := s.line(s.pending, s.receipt); err != nil {
			return 0, s.fail(err)
		}
		s.pending = s.pending[:0]
		remaining = remaining[end+1:]
	}
	return len(p), nil
}
func (s *producerStream) line(line []byte, receipt time.Time) error {
	if !utf8.Valid(line) {
		return ErrProducerOutput
	}
	line = bytes.TrimSpace(line)
	if len(line) == 0 {
		return nil
	}
	message := string(line)
	if line[0] == '{' {
		v, err := strictJSON(line)
		if err != nil {
			return ErrProducerOutput
		}
		m, ok := v.(map[string]any)
		if !ok {
			return ErrProducerOutput
		}
		msg, msgOK := m["msg"].(string)
		level, levelOK := m["level"].(string)
		if !msgOK || !levelOK || level == "error" || level == "fatal" || level == "panic" {
			return ErrProducerOutput
		}
		message = msg
	}
	kind, schema, prefix := "", "", ""
	switch {
	case strings.HasPrefix(message, "ARR_ANCHOR "):
		kind, schema, prefix = "anchor", "producer-anchor", "ARR_ANCHOR "
	case strings.HasPrefix(message, "ARR_EVENT "):
		kind, schema, prefix = "client", "client-event", "ARR_EVENT "
	case strings.HasPrefix(message, "ARR_SUMMARY "):
		kind, schema, prefix = "summary", "generator-summary", "ARR_SUMMARY "
	default:
		if strings.HasPrefix(message, "ARR_") {
			return ErrProducerOutput
		}
		return nil
	}
	payload := []byte(strings.TrimPrefix(message, prefix))
	v, err := strictJSON(payload)
	if err != nil || schemas.Validate(schema, v) != nil {
		return ErrProducerOutput
	}
	m, ok := v.(map[string]any)
	if !ok || m["run_id"] != s.runID || s.seenSummary {
		return ErrProducerOutput
	}
	var anchor ProducerAnchor
	switch kind {
	case "anchor":
		if s.seenAnchor {
			return ErrProducerOutput
		}
		anchor, err = DecodeProducerAnchor(payload)
		if err != nil {
			return err
		}
	case "client":
		if !s.seenAnchor {
			return ErrProducerOutput
		}
	case "summary":
		if !s.seenAnchor || m["k6_version"] != "2.3.0" {
			return ErrProducerOutput
		}
		for _, key := range []string{"actual", "terminal", "iterations"} {
			n, ok := m[key].(json.Number)
			count, e := n.Int64()
			if !ok || e != nil || count != s.clients {
				return ErrProducerOutput
			}
		}
	}
	if err = s.record(ProducerRecord{kind, bytes.Clone(payload), receipt}); err != nil {
		return err
	}
	switch kind {
	case "anchor":
		s.seenAnchor = true
		s.anchor <- ProducerObservation{anchor, receipt}
	case "client":
		s.clients++
	case "summary":
		s.seenSummary = true
	}
	return nil
}
func (s *producerStream) finish() error {
	if s.err != nil {
		return s.err
	}
	if len(s.pending) > 0 {
		if err := s.line(s.pending, s.receipt); err != nil {
			return s.fail(err)
		}
		s.pending = nil
	}
	if !s.seenAnchor || !s.seenSummary {
		return s.fail(ErrProducerOutput)
	}
	return nil
}
