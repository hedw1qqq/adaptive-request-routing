package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"runtime"
)

const runnerExecutableLimit = 128 << 20

type runnerExecutableObservation struct {
	SchemaVersion   int    `json:"schema_version"`
	ProtocolVersion int    `json:"protocol_version"`
	Kind            string `json:"kind"`
	RunID           string `json:"run_id"`
	Phase           string `json:"phase"`
	Status          string `json:"status"`
	Bytes           int64  `json:"bytes"`
	SHA256          string `json:"sha256"`
	GoVersion       string `json:"go_version"`
	GOOS            string `json:"goos"`
	GOARCH          string `json:"goarch"`
	ResearchResults bool   `json:"research_results"`
}

func observeRunnerExecutable(path, runID string, limit int64) (runnerExecutableObservation, error) {
	x := runnerExecutableObservation{SchemaVersion: 1, ProtocolVersion: 2, Kind: "runner_executable_observation", RunID: runID,
		GoVersion: runtime.Version(), GOOS: runtime.GOOS, GOARCH: runtime.GOARCH}
	if limit <= 0 || limit > runnerExecutableLimit {
		return x, ErrRunArtifacts
	}
	before, err := os.Lstat(path)
	if err != nil || !before.Mode().IsRegular() || before.Size() <= 0 || before.Size() > limit {
		return x, errors.Join(ErrRunArtifacts, err)
	}
	f, err := os.Open(path)
	if err != nil {
		return x, errors.Join(ErrRunArtifacts, err)
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil || !os.SameFile(before, opened) {
		return x, errors.Join(ErrRunArtifacts, err)
	}
	digest := sha256.New()
	size, err := io.CopyBuffer(digest, io.LimitReader(f, limit+1), make([]byte, 64<<10))
	if err != nil {
		return x, errors.Join(ErrRunArtifacts, err)
	}
	after, err := os.Lstat(path)
	end, statErr := f.Stat()
	if err != nil || statErr != nil || !os.SameFile(before, after) || !os.SameFile(before, end) ||
		size != before.Size() || before.Size() != after.Size() || before.Size() != end.Size() ||
		!before.ModTime().Equal(after.ModTime()) || !before.ModTime().Equal(end.ModTime()) {
		return x, errors.Join(ErrRunArtifacts, err, statErr)
	}
	x.Bytes, x.SHA256 = size, hex.EncodeToString(digest.Sum(nil))
	return x, nil
}

func captureComposeRunner(a *runArtifacts, runID string) (string, runnerExecutableObservation, error) {
	path, err := os.Executable()
	if err != nil {
		return "", runnerExecutableObservation{}, errors.Join(ErrRunArtifacts, err)
	}
	x, err := observeRunnerExecutable(path, runID, runnerExecutableLimit)
	if err != nil {
		return path, x, err
	}
	x.Phase, x.Status = "before", "captured"
	a.allowed["runner-executable-before.json"], a.allowed["runner-executable-after.json"] = true, true
	return path, x, a.writeJSON("runner-executable-before.json", x, true)
}

func verifyComposeRunner(a *runArtifacts, path string, before runnerExecutableObservation) error {
	after, err := observeRunnerExecutable(path, before.RunID, runnerExecutableLimit)
	after.Phase, after.Status = "after", "unchanged"
	expected := before
	expected.Phase, expected.Status = after.Phase, after.Status
	if err != nil || after != expected {
		err = errors.Join(ErrRunArtifacts, err)
		after.Status = "invalid"
	}
	return errors.Join(err, a.writeJSON("runner-executable-after.json", after, true))
}
