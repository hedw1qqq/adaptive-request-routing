package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

const batchInputsMaxBytes = 8 << 20

// Exact strings retain the Go-normalized plan/template bytes and original
// registration bytes. Re-encoding floats/maps in another runtime is unnecessary.
type preparedBatchInputs struct {
	SchemaVersion   int                         `json:"schema_version"`
	ProtocolVersion int                         `json:"protocol_version"`
	Kind            string                      `json:"kind"`
	ResearchResults bool                        `json:"research_results"`
	PlanJSON        string                      `json:"plan_json"`
	Templates       map[string]string           `json:"templates"`
	Registration    *preparedRegistrationInputs `json:"registration"`
}

type preparedRegistrationInputs struct {
	RegistrationJSON   string  `json:"registration_json"`
	PilotSelectionJSON *string `json:"pilot_selection_json"`
}

func prepareBatchInputs(plan Plan, resolvers map[string]*JobResolver, registration *VerifiedRegistration) ([]byte, error) {
	planJSON, err := json.Marshal(plan)
	if err != nil {
		return nil, err
	}
	inputs := preparedBatchInputs{SchemaVersion: 1, ProtocolVersion: 2, Kind: "protocol2_prepared_inputs", PlanJSON: string(planJSON), Templates: map[string]string{}}
	for profile, resolver := range resolvers {
		inputs.Templates[profile] = string(resolver.template)
	}
	if plan.Kind == "protocol2_registered_plan" {
		if registration == nil || registration.registrationJSON == "" {
			return nil, ErrBatchPlan
		}
		inputs.Registration = &preparedRegistrationInputs{RegistrationJSON: registration.registrationJSON}
		if registration.pilotSelectionJSON != nil {
			value := *registration.pilotSelectionJSON
			inputs.Registration.PilotSelectionJSON = &value
		}
	}
	raw, err := json.Marshal(inputs)
	if err != nil {
		return nil, err
	}
	value, err := strictJSON(raw)
	if err != nil || schemas.Validate("batch-inputs", value) != nil {
		return nil, ErrBatchPlan
	}
	if _, _, err := preparedInputsDescriptor(raw); err != nil {
		return nil, err
	}
	return raw, nil
}

func preparedInputsDescriptor(raw []byte) (string, int64, error) {
	if len(raw) == 0 || len(raw)+1 > batchInputsMaxBytes || !utf8.Valid(raw) || !json.Valid(raw) {
		return "", 0, ErrBatchPlan
	}
	hash := sha256.New()
	_, _ = hash.Write(raw)
	_, _ = hash.Write([]byte{'\n'})
	return hex.EncodeToString(hash.Sum(nil)), int64(len(raw) + 1), nil
}

func (b *PreparedBatch) batchInputsJSON() []byte {
	if b == nil {
		return nil
	}
	return append([]byte(nil), b.inputs...)
}
