package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
)

// ArtifactReference paths are relative to the registration directory.
type ArtifactReference struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
}
type artifactWire ArtifactReference

func (*artifactWire) RequiredKeys() []string { return []string{"path", "sha256"} }
func (r *ArtifactReference) UnmarshalJSON(data []byte) error {
	var value artifactWire
	if err := contracts.DecodeStrict(data, &value); err != nil {
		return err
	}
	*r = ArtifactReference(value)
	return nil
}

type registrationConfig struct {
	SchemaVersion   int                `json:"schema_version"`
	ProtocolVersion int                `json:"protocol_version"`
	Kind            string             `json:"kind"`
	PrimaryBlocks   int                `json:"primary_blocks"`
	WarmupSeconds   int                `json:"warmup_seconds"`
	DrainSeconds    int                `json:"drain_seconds"`
	CooldownSeconds int                `json:"cooldown_seconds"`
	OrderSeed       uint64             `json:"schedule_order_seed"`
	E09Rates        []float64          `json:"e09_rates"`
	E09Source       *ArtifactReference `json:"e09_source"`
}
type pilotSelection struct {
	SchemaVersion   int                 `json:"schema_version"`
	ProtocolVersion int                 `json:"protocol_version"`
	Kind            string              `json:"kind"`
	PilotBlockIDs   []int               `json:"pilot_block_ids"`
	E09Rates        []float64           `json:"e09_rates"`
	Inputs          []ArtifactReference `json:"inputs"`
}

func (*registrationConfig) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "kind", "primary_blocks", "warmup_seconds",
		"drain_seconds", "cooldown_seconds", "schedule_order_seed", "e09_rates"}
}
func (*pilotSelection) RequiredKeys() []string {
	return []string{"schema_version", "protocol_version", "kind", "pilot_block_ids", "e09_rates", "inputs"}
}

// VerifiedRegistration cannot be constructed with trusted fields by callers.
// It proves file integrity and parameter agreement, not scientific eligibility.
type VerifiedRegistration struct {
	config             registrationConfig
	hash               string
	registrationJSON   string
	pilotSelectionJSON *string
}

func (v *VerifiedRegistration) Options() PlanOptions {
	c := v.config
	return PlanOptions{PrimaryBlocks: c.PrimaryBlocks, WarmupSeconds: c.WarmupSeconds,
		DrainSeconds: c.DrainSeconds, CooldownSeconds: c.CooldownSeconds, OrderSeed: c.OrderSeed,
		E09Rates: slices.Clone(c.E09Rates), Mode: Registered, Registration: v}
}
func (v *VerifiedRegistration) matches(c PlanOptions) bool {
	x := v.config
	return v.hash != "" && c.PrimaryBlocks == x.PrimaryBlocks && c.WarmupSeconds == x.WarmupSeconds &&
		c.DrainSeconds == x.DrainSeconds && c.CooldownSeconds == x.CooldownSeconds &&
		c.OrderSeed == x.OrderSeed && slices.Equal(c.E09Rates, x.E09Rates)
}

// LoadRegistration strictly validates bounded metadata and streams evidence
// hashes. It does not execute workloads or mark precision/calibration gates done.
func LoadRegistration(path string) (*VerifiedRegistration, error) {
	return LoadRegistrationWithEvidence(path, filepath.Dir(path))
}

// LoadRegistrationWithEvidence uses an explicit base for selection/pilot files.
// The original registration bytes are still loaded and hashed exactly once;
// this permits replay from a captured metadata file without copying bulk raw.
func LoadRegistrationWithEvidence(path, evidenceDirectory string) (*VerifiedRegistration, error) {
	if evidenceDirectory == "" {
		return nil, errors.New("registration evidence directory required")
	}
	var c registrationConfig
	var capturedSelection *string
	data, err := readMetadata(path, &c)
	if err != nil {
		return nil, err
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil || fields["e09_source"] == nil {
		return nil, errors.New("registration requires explicit e09_source (nullable)")
	}
	if c.SchemaVersion != 1 || c.ProtocolVersion != 2 || c.Kind != "protocol2_plan_registration" ||
		(c.PrimaryBlocks != 10 && c.PrimaryBlocks != 20) || (c.WarmupSeconds != 90 && c.WarmupSeconds != 180) ||
		c.DrainSeconds != 5 || c.CooldownSeconds != 30 {
		return nil, errors.New("registration violates protocol2 phases/n/version")
	}
	if err := validateRates(c.E09Rates); err != nil {
		return nil, err
	}
	if c.E09Source == nil && !slices.Equal(c.E09Rates, []float64{.8, 1, 1.2}) {
		return nil, errors.New("nondefault E09 rates require pilot provenance")
	}
	if c.E09Source != nil {
		base := evidenceDirectory
		source, err := verifyArtifact(base, *c.E09Source)
		if err != nil {
			return nil, err
		}
		var selection pilotSelection
		selectionData, err := readMetadata(source, &selection)
		if err != nil {
			return nil, err
		}
		sourceHash := sha256.Sum256(selectionData)
		if hex.EncodeToString(sourceHash[:]) != c.E09Source.SHA256 {
			return nil, errors.New("pilot selection changed while reading")
		}
		captured := string(selectionData)
		capturedSelection = &captured
		if selection.SchemaVersion != 1 || selection.ProtocolVersion != 2 || selection.Kind != "e09_pilot_selection" ||
			!slices.Equal(selection.PilotBlockIDs, []int{1001, 1002, 1003}) || !slices.Equal(selection.E09Rates, c.E09Rates) || len(selection.Inputs) == 0 {
			return nil, errors.New("pilot selection does not match registered E09 rates/blocks")
		}
		seen := map[string]bool{}
		for _, input := range selection.Inputs {
			resolved, err := verifyArtifact(base, input)
			if err != nil {
				return nil, err
			}
			if seen[resolved] {
				return nil, errors.New("duplicate pilot input")
			}
			seen[resolved] = true
		}
	}
	hash := sha256.Sum256(data)
	return &VerifiedRegistration{config: c, hash: hex.EncodeToString(hash[:]), registrationJSON: string(data), pilotSelectionJSON: capturedSelection}, nil
}

func readMetadata(path string, destination any) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() {
		return nil, errors.New("metadata must be a regular file")
	}
	data, err := io.ReadAll(io.LimitReader(f, 65537))
	if err != nil || len(data) > 65536 {
		return nil, errors.New("metadata unreadable or exceeds 64KiB")
	}
	if err := contracts.DecodeStrict(data, destination); err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	return data, nil
}

func verifyArtifact(base string, reference ArtifactReference) (string, error) {
	decoded, err := hex.DecodeString(reference.SHA256)
	if err != nil || len(decoded) != 32 || strings.ToLower(reference.SHA256) != reference.SHA256 {
		return "", errors.New("artifact requires lowercase SHA256")
	}
	if !filepath.IsLocal(reference.Path) || strings.ContainsAny(reference.Path, "\\:") {
		return "", errors.New("artifact path must be local slash-separated relative path")
	}
	for _, part := range strings.Split(reference.Path, "/") {
		if part == "" || part == "." || part == ".." {
			return "", errors.New("artifact path must not contain empty/dot segments")
		}
	}
	base, err = filepath.Abs(base)
	if err != nil {
		return "", err
	}
	base, err = filepath.EvalSymlinks(base)
	if err != nil {
		return "", err
	}
	path, err := filepath.EvalSymlinks(filepath.Join(base, reference.Path))
	if err != nil {
		return "", err
	}
	rel, err := filepath.Rel(base, path)
	if err != nil || !filepath.IsLocal(rel) {
		return "", errors.New("artifact symlink escapes registration directory")
	}
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() {
		return "", errors.New("artifact must be a regular file")
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, f); err != nil {
		return "", err
	}
	if hex.EncodeToString(hash.Sum(nil)) != reference.SHA256 {
		return "", fmt.Errorf("artifact hash mismatch: %s", reference.Path)
	}
	return path, nil
}
