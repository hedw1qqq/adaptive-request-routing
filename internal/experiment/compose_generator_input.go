package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path/filepath"
)

const generatorScriptLimit = 1 << 20

type generatorScriptIdentity struct {
	Payload string `json:"payload"`
	Bytes   int    `json:"bytes"`
	SHA256  string `json:"sha256"`
}

type generatorInputSnapshot struct {
	SchemaVersion   int                                `json:"schema_version"`
	ProtocolVersion int                                `json:"protocol_version"`
	Kind            string                             `json:"kind"`
	Phase           string                             `json:"phase"`
	Status          string                             `json:"status"`
	ResearchResults bool                               `json:"research_results"`
	Files           map[string]generatorScriptIdentity `json:"files"`
}

func readGeneratorScript(path string) ([]byte, error) {
	before, err := os.Lstat(path)
	if err != nil || !before.Mode().IsRegular() || before.Size() <= 0 || before.Size() > generatorScriptLimit {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil || !os.SameFile(before, opened) {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	raw, err := io.ReadAll(io.LimitReader(f, generatorScriptLimit+1))
	if err != nil {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	after, err := os.Lstat(path)
	end, statErr := f.Stat()
	if err != nil || statErr != nil || !os.SameFile(before, after) || !os.SameFile(before, end) ||
		before.Size() != after.Size() || before.Size() != end.Size() || !before.ModTime().Equal(after.ModTime()) ||
		!before.ModTime().Equal(end.ModTime()) || int64(len(raw)) != before.Size() {
		return nil, errors.Join(ErrRunArtifacts, err, statErr)
	}
	return raw, nil
}

func scriptIdentity(name string, raw []byte) generatorScriptIdentity {
	digest := sha256.Sum256(raw)
	return generatorScriptIdentity{Payload: "generator-" + name, Bytes: len(raw), SHA256: hex.EncodeToString(digest[:])}
}

func prepareComposeGenerator(a *runArtifacts, root string, mono ...bool) (generatorInputSnapshot, error) {
	snapshot := generatorInputSnapshot{SchemaVersion: 1, ProtocolVersion: 2, Kind: "generator_input_snapshot", Phase: "before", Status: "captured", Files: map[string]generatorScriptIdentity{}}
	if len(mono) > 1 {
		return snapshot, ErrRunArtifacts
	}
	for _, name := range []string{"generator-core.mjs", "generator-workload.mjs", "generator-source-before.json", "generator-source-after.json"} {
		a.allowed[name] = true
	}
	input := filepath.Join(a.directory, "input", "load")
	if err := os.Mkdir(input, 0755); err != nil {
		return snapshot, errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Chmod(input, 0755); err != nil {
		return snapshot, errors.Join(ErrRunArtifacts, err)
	}
	names := []string{"core.mjs", "workload.mjs"}
	if len(mono) == 1 && mono[0] {
		names = append(names, "monotonic-core.mjs", "monotonic-bound-core.mjs", "monotonic-bound-workload.mjs")
	}
	for _, name := range names {
		a.allowed["generator-"+name] = true
		raw, err := readGeneratorScript(filepath.Join(root, "load", name))
		if err != nil {
			return snapshot, err
		}
		identity := scriptIdentity(name, raw)
		payload, err := a.file(identity.Payload)
		if err != nil {
			return snapshot, err
		}
		if _, err := payload.Write(raw); err != nil {
			return snapshot, err
		}
		if err := payload.sync(); err != nil {
			return snapshot, errors.Join(ErrRunArtifacts, err)
		}
		path := filepath.Join(input, name)
		file, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0644)
		if err != nil {
			return snapshot, errors.Join(ErrRunArtifacts, err)
		}
		_, writeErr := file.Write(raw)
		syncErr := file.Sync()
		closeErr := file.Close()
		if err := errors.Join(writeErr, syncErr, closeErr, os.Chmod(path, 0644)); err != nil {
			return snapshot, errors.Join(ErrRunArtifacts, err)
		}
		snapshot.Files[name] = identity
	}
	return snapshot, a.writeJSON("generator-source-before.json", snapshot, true)
}

func verifyComposeGenerator(a *runArtifacts, before generatorInputSnapshot) error {
	after := before
	after.Phase, after.Status = "after", "unchanged"
	var failure error
	for name, want := range before.Files {
		for _, path := range []string{filepath.Join(a.directory, "input", "load", name), filepath.Join(a.directory, want.Payload)} {
			raw, err := readGeneratorScript(path)
			if err != nil || scriptIdentity(name, raw) != want {
				failure = errors.Join(failure, ErrRunArtifacts, err)
			}
		}
	}
	if failure != nil {
		after.Status = "invalid"
	}
	return errors.Join(failure, a.writeJSON("generator-source-after.json", after, true))
}
