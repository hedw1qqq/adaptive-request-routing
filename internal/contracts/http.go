package contracts

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"reflect"
	"strings"
	"unicode/utf8"
)

type WorkRequest struct {
	SchemaVersion int    `json:"schema_version"`
	RunID         string `json:"run_id"`
	RequestID     string `json:"request_id"`
	WorkIndex     uint64 `json:"work_index"`
	WorkClass     string `json:"work_class"`
}

func (WorkRequest) RequiredKeys() []string {
	return []string{"schema_version", "run_id", "request_id", "work_index", "work_class"}
}
func (r WorkRequest) Validate() error {
	if r.SchemaVersion != 1 || !identifier(r.RunID, 64) || !identifier(r.RequestID, 128) || (r.WorkClass != "short" && r.WorkClass != "long") {
		return errors.New("invalid work request")
	}
	return nil
}

type WorkResponse struct {
	SchemaVersion int    `json:"schema_version"`
	RunID         string `json:"run_id"`
	RequestID     string `json:"request_id"`
	ReplicaID     string `json:"replica_id"`
	Result        string `json:"result"`
}

func (WorkResponse) RequiredKeys() []string {
	return []string{"schema_version", "run_id", "request_id", "replica_id", "result"}
}

type ErrorResponse struct {
	SchemaVersion int     `json:"schema_version"`
	ErrorCode     string  `json:"error_code"`
	RequestID     *string `json:"request_id"`
	ReplicaID     *string `json:"replica_id"`
}

type AdminState struct {
	RunID             string  `json:"run_id"`
	EventID           string  `json:"event_id"`
	ServiceMultiplier float64 `json:"service_multiplier"`
	Available         bool    `json:"available"`
	FailProbability   float64 `json:"fail_probability"`
}

func (AdminState) RequiredKeys() []string {
	return []string{"run_id", "event_id", "service_multiplier", "available", "fail_probability"}
}
func (s AdminState) Validate() error {
	if !identifier(s.RunID, 64) || !identifier(s.EventID, 64) || !finite(s.ServiceMultiplier) || s.ServiceMultiplier <= 0 || !finite(s.FailProbability) || s.FailProbability < 0 || s.FailProbability > 1 {
		return errors.New("invalid admin state")
	}
	return nil
}

type AdminResponse struct {
	EventID         string     `json:"event_id"`
	State           AdminState `json:"state"`
	AppliedAtUTC    string     `json:"applied_at_utc"`
	ReplicaOffsetNS int64      `json:"replica_offset_ns"`
}

func identifier(value string, max int) bool {
	return strings.TrimSpace(value) != "" && utf8.RuneCountInString(value) <= max
}
func finite(value float64) bool { return !math.IsNaN(value) && !math.IsInf(value, 0) }

// DecodeStrict rejects duplicates at every depth, unknown fields, trailing data,
// null required values, and absent zero-valued required fields.
func DecodeStrict(data []byte, destination any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	if err := scanValue(decoder); err != nil {
		return err
	}
	if _, err := decoder.Token(); err != io.EOF {
		return errors.New("trailing JSON data")
	}
	if bytes.Equal(bytes.TrimSpace(data), []byte("null")) {
		return errors.New("null document")
	}
	if err := exactFields(data, reflect.TypeOf(destination)); err != nil {
		return err
	}
	if required, ok := destination.(interface{ RequiredKeys() []string }); ok {
		var fields map[string]json.RawMessage
		if err := json.Unmarshal(data, &fields); err != nil {
			return err
		}
		for _, key := range required.RequiredKeys() {
			value, exists := fields[key]
			if !exists || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
				return fmt.Errorf("missing or null field %s", key)
			}
		}
	}
	decoder = json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	return decoder.Decode(destination)
}

// encoding/json accepts case-insensitive aliases even with DisallowUnknownFields.
// v1 schemas use exact keys. Check struct names before the permissive decoder.
func exactFields(data []byte, target reflect.Type) error {
	if target == nil {
		return errors.New("nil destination")
	}
	for target.Kind() == reflect.Pointer {
		target = target.Elem()
	}
	if target.Kind() != reflect.Struct || bytes.Equal(bytes.TrimSpace(data), []byte("null")) {
		return nil
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil {
		return err
	}
	names := make(map[string]reflect.Type, target.NumField())
	for i := 0; i < target.NumField(); i++ {
		field := target.Field(i)
		if !field.IsExported() {
			continue
		}
		name := strings.Split(field.Tag.Get("json"), ",")[0]
		if name == "-" {
			continue
		}
		if name == "" {
			name = field.Name
		}
		names[name] = field.Type
	}
	for key, value := range fields {
		field, exists := names[key]
		if !exists {
			return fmt.Errorf("unknown JSON field %s", key)
		}
		if err := exactFields(value, field); err != nil {
			return err
		}
	}
	return nil
}

func scanValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return err
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := make(map[string]bool)
		for decoder.More() {
			token, err := decoder.Token()
			if err != nil {
				return err
			}
			key, ok := token.(string)
			if !ok {
				return errors.New("invalid JSON key")
			}
			if seen[key] {
				return fmt.Errorf("duplicate JSON key %s", key)
			}
			seen[key] = true
			if err := scanValue(decoder); err != nil {
				return err
			}
		}
	case '[':
		for decoder.More() {
			if err := scanValue(decoder); err != nil {
				return err
			}
		}
	default:
		return errors.New("unexpected delimiter")
	}
	_, err = decoder.Token()
	return err
}
