package experiment

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"sort"
	"sync"
)

var ErrRunArtifacts = errors.New("run: artifact ownership, budget or IO failure")

const receiptReserve = 16 << 10

var runFiles = map[string]bool{"resolution.json": true, "resolved-config.json": true, "load-plan.json": true, "admin-targets.json": true, "k6-config.json": true, "boot-observations.jsonl": true, "timeline.jsonl": true, "k6.stdout": true, "k6.stderr": true, "client-events.jsonl": true, "generator-summary.json": true, "producer-anchor.json": true, "producer-binding.json": true}

type runArtifacts struct {
	mu          sync.Mutex
	directory   string
	limit, used int64
	reserve     int64
	files       map[string]*runFile
	closed      bool
	allowed     map[string]bool
}
type runFile struct {
	owner *runArtifacts
	file  *os.File
}

func newRunArtifacts(directory string, budget int64) (*runArtifacts, error) {
	return newRunArtifactsWithReserve(directory, budget, receiptReserve)
}

func newComposeRunArtifacts(directory string, budget int64, members int) (*runArtifacts, error) {
	if err := ValidateComposeArtifactBudget(budget, members); err != nil {
		return nil, err
	}
	return newRunArtifactsWithReserve(directory, budget, receiptReserve+int64(members)*512)
}

// ValidateComposeArtifactBudget exposes the same pure reserve gate used before
// creating per-run output, so a serial batch can reject all jobs up front.
func ValidateComposeArtifactBudget(budget int64, members int) error {
	if members < 1 || members > 128 || budget < 64<<10 || budget > 1<<40 || budget <= receiptReserve+int64(members)*512 {
		return ErrRunArtifacts
	}
	return nil
}

func newRunArtifactsWithReserve(directory string, budget, reserve int64) (*runArtifacts, error) {
	if budget < 64<<10 || budget > 1<<40 || directory == "" || reserve < receiptReserve || reserve > 128<<10 || budget <= reserve {
		return nil, ErrRunArtifacts
	}
	path, err := filepath.Abs(directory)
	if err != nil {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	allowed := make(map[string]bool, len(runFiles))
	for name, ok := range runFiles {
		allowed[name] = ok
	}
	return &runArtifacts{directory: path, limit: budget, reserve: reserve, files: map[string]*runFile{}, allowed: allowed}, nil
}
func (a *runArtifacts) file(name string) (*runFile, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if !a.allowed[name] || a.closed {
		return nil, ErrRunArtifacts
	}
	if f := a.files[name]; f != nil {
		return f, nil
	}
	f, err := os.OpenFile(filepath.Join(a.directory, name), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return nil, errors.Join(ErrRunArtifacts, err)
	}
	w := &runFile{a, f}
	a.files[name] = w
	return w, nil
}
func (f *runFile) Write(p []byte) (int, error) {
	a := f.owner
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.closed || int64(len(p)) > a.limit-a.reserve-a.used {
		return 0, ErrRunArtifacts
	}
	n, err := f.file.Write(p)
	a.used += int64(n)
	if err == nil && n != len(p) {
		err = io.ErrShortWrite
	}
	if err != nil {
		return n, errors.Join(ErrRunArtifacts, err)
	}
	return n, nil
}
func (f *runFile) sync() error {
	f.owner.mu.Lock()
	defer f.owner.mu.Unlock()
	return f.file.Sync()
}
func (a *runArtifacts) writeJSON(name string, value any, durable bool) error {
	f, err := a.file(name)
	if err != nil {
		return err
	}
	if err := json.NewEncoder(f).Encode(value); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	if durable {
		if err := f.sync(); err != nil {
			return errors.Join(ErrRunArtifacts, err)
		}
	}
	return nil
}

// Called only after both producer and controller have joined. Hash streaming
// keeps memory bounded independently of the size of the raw files.
func (a *runArtifacts) closePayloads() (map[string]string, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.closed {
		return nil, ErrRunArtifacts
	}
	a.closed = true
	names := make([]string, 0, len(a.files))
	for name := range a.files {
		names = append(names, name)
	}
	sort.Strings(names)
	hashes := map[string]string{}
	var result error
	for _, name := range names {
		f := a.files[name].file
		result = errors.Join(result, f.Sync(), f.Close())
		r, err := os.Open(filepath.Join(a.directory, name))
		if err != nil {
			result = errors.Join(result, err)
			continue
		}
		h := sha256.New()
		_, err = io.Copy(h, r)
		err = errors.Join(err, r.Close())
		if err != nil {
			result = errors.Join(result, err)
			continue
		}
		hashes[name] = hex.EncodeToString(h.Sum(nil))
	}
	if result != nil {
		return hashes, errors.Join(ErrRunArtifacts, result)
	}
	return hashes, nil
}
func (a *runArtifacts) receipt(value any) error {
	raw, err := json.Marshal(value)
	if err != nil || int64(len(raw)+1) > a.reserve {
		return ErrRunArtifacts
	}
	raw = append(raw, '\n')
	// Atomic exclusive publication: a failed Sync never exposes a final receipt,
	// and a second call cannot replace an existing one. A failed pending file is
	// retained for diagnostics, not accepted as the final execution receipt.
	pending := filepath.Join(a.directory, ".execution-receipt.pending")
	f, err := os.OpenFile(pending, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	n, writeErr := f.Write(raw)
	if writeErr == nil && n != len(raw) {
		writeErr = io.ErrShortWrite
	}
	err = errors.Join(writeErr, f.Sync(), f.Close())
	if err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	if err := os.Link(pending, filepath.Join(a.directory, "execution-receipt.json")); err != nil {
		return errors.Join(ErrRunArtifacts, err)
	}
	// Publication has succeeded. Unlinking our temporary hard-link alias is
	// housekeeping: failure leaves identical bytes and must not turn the returned
	// status into "invalid" while the published receipt says "completed".
	// This single path was exclusively created above in the owned directory.
	_ = os.Remove(pending)
	return nil
}
