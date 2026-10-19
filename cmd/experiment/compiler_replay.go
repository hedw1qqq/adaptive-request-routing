package main

import (
	"encoding/json"
	"errors"
	"flag"
	"io"
	"os"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func readCompilerInputs(path string) ([]byte, error) {
	before, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !before.Mode().IsRegular() || before.Size() > experiment.MaxCompilerReplayInputBytes {
		return nil, errors.New("invalid compiler input file")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	opened, statErr := f.Stat()
	if statErr != nil || !os.SameFile(before, opened) {
		return nil, errors.Join(errors.New("compiler input identity changed"), statErr, f.Close())
	}
	raw, readErr := io.ReadAll(io.LimitReader(f, experiment.MaxCompilerReplayInputBytes+1))
	after, afterErr := f.Stat()
	closeErr := f.Close()
	current, currentErr := os.Lstat(path)
	if readErr != nil || afterErr != nil || closeErr != nil || currentErr != nil || len(raw) > experiment.MaxCompilerReplayInputBytes ||
		!os.SameFile(opened, current) || opened.Size() != after.Size() || after.Size() != current.Size() ||
		!opened.ModTime().Equal(after.ModTime()) || !after.ModTime().Equal(current.ModTime()) {
		return nil, errors.Join(errors.New("compiler input changed/IO/budget failure"), readErr, afterErr, closeErr, currentErr)
	}
	return raw, nil
}

func compilerReplayCommand(args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment reproduce-batch", flag.ContinueOnError)
	f.SetOutput(io.Discard)
	inputs := f.String("inputs", "", "exact prepared batch-inputs.json")
	schedulePath := f.String("schedule", "", "captured canonical batch-schedule.json")
	requestsPath := f.String("requests", "", "strict array of selected coordinates and run identities")
	registrationPath := f.String("registration", "", "exact captured registration JSON for registered replay")
	evidenceRoot := f.String("registration-evidence-root", "", "explicit selection/pilot file directory")
	if err := f.Parse(args); err != nil {
		return err
	}
	if *inputs == "" || *schedulePath == "" || *requestsPath == "" || f.NArg() != 0 || *evidenceRoot != "" && *registrationPath == "" {
		return errors.New("replay requires inputs/schedule/requests; evidence root requires registration; no positional arguments")
	}
	raw, err := readCompilerInputs(*inputs)
	if err != nil {
		return err
	}
	var schedule experiment.BatchSchedule
	if err := readBatchJSON(*schedulePath, &schedule); err != nil {
		return err
	}
	var values []json.RawMessage
	if err := readBatchJSON(*requestsPath, &values); err != nil {
		return err
	}
	if values == nil || len(values) > experiment.MaxCompilerReplayRequests {
		return errors.New("replay requests must be a bounded array")
	}
	requests := make([]experiment.CompilerReplayRequest, len(values))
	for i, value := range values {
		if err := contracts.DecodeStrict(value, &requests[i]); err != nil {
			return err
		}
	}
	var registration *experiment.VerifiedRegistration
	if *registrationPath != "" {
		if *evidenceRoot == "" {
			registration, err = experiment.LoadRegistration(*registrationPath)
		} else {
			registration, err = experiment.LoadRegistrationWithEvidence(*registrationPath, *evidenceRoot)
		}
		if err != nil {
			return err
		}
	}
	result, err := experiment.ReproduceBatch(raw, schedule, requests, registration)
	if err != nil {
		return err
	}
	encoded, err := json.Marshal(result)
	if err != nil {
		return err
	}
	if len(encoded)+1 > experiment.MaxCompilerReplayOutputBytes {
		return errors.New("compiler response byte bound exceeded")
	}
	encoded = append(encoded, '\n')
	written, err := output.Write(encoded)
	if written != len(encoded) && err == nil {
		err = io.ErrShortWrite
	}
	return err
}
