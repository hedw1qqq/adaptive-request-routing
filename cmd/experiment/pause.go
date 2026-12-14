package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
	"io"
	"os"
	"time"
)

func pauseCheck(ctx context.Context, args []string, out io.Writer) error {
	fs := flag.NewFlagSet("pause-check", flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	admin := fs.String("admin", "", "isolated replica admin HTTP origin")
	run := fs.String("run-id", "", "run identity")
	id := fs.String("replica-id", "", "replica identity")
	path := fs.String("out", "", "new service control JSONL")
	offset := fs.Duration("offset", 0, "pause offset from local controller start")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() != 0 || *path == "" || *offset < 0 || *offset > 24*time.Hour {
		return errors.New("pause-check --admin URL --run-id ID --replica-id ID --out FILE [--offset DURATION]")
	}
	c, err := experiment.NewController(*run, []experiment.AdminTarget{{ID: *id, Origin: *admin}}, experiment.ControlOptions{Timeout: time.Second})
	if err != nil {
		return err
	}
	defer c.Close()
	f, err := os.OpenFile(*path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	err = c.RunPausePair(ctx, *id, time.Now(), *offset, f)
	if err = errors.Join(err, f.Sync(), f.Close()); err != nil {
		return err
	}
	return json.NewEncoder(out).Encode(map[string]any{"kind": "functional_pause_check", "research_results": false, "timeline": *path})
}
