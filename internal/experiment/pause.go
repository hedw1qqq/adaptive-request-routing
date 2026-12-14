package experiment

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
)

const pauseDuration = 1250 * time.Millisecond

type serviceRecord struct {
	Kind     string                 `json:"kind"`
	Command  replica.ServiceCommand `json:"command"`
	Planned  int64                  `json:"planned_ns"`
	Send     int64                  `json:"send_ns"`
	Receive  int64                  `json:"receive_ns"`
	Recovery bool                   `json:"recovery"`
	Status   int                    `json:"http_status"`
	Ack      *replica.ServiceAck    `json:"ack"`
}

func (c *Controller) serviceExchange(ctx context.Context, method, url string, body []byte, out any) (int, error) {
	req, err := http.NewRequestWithContext(ctx, method, url, bytes.NewReader(body))
	if err != nil {
		return 0, err
	}
	req.GetBody = nil
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := c.client.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return resp.StatusCode, fmt.Errorf("service admin HTTP %d", resp.StatusCode)
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxControlResponse+1))
	media, _, parseErr := mime.ParseMediaType(resp.Header.Get("Content-Type"))
	if err != nil || len(raw) > maxControlResponse || !utf8.Valid(raw) || parseErr != nil || media != "application/json" || contracts.DecodeStrict(raw, out) != nil {
		return 200, errors.New("invalid service admin response")
	}
	return 200, nil
}

// RunPausePair owns a fresh controller and an exclusively managed replica.
// The origin belongs to the controller clock, never to the replica boot clock.
func (c *Controller) RunPausePair(parent context.Context, id string, origin time.Time, offset time.Duration, w io.Writer) error {
	base := c.origins[id]
	if base == "" || origin.IsZero() || w == nil || offset < 0 || offset > 24*time.Hour {
		return errors.New("invalid pause plan")
	}
	c.mu.Lock()
	if c.closed || c.initialized || c.eventsStarted {
		c.mu.Unlock()
		return errors.New("controller already used")
	}
	c.initialized = true
	c.eventsStarted = true
	c.mu.Unlock()
	ctx, stop := c.operationContext(parent)
	defer stop()
	var boot replica.Lifecycle
	if _, err := c.serviceExchange(ctx, "GET", base+"/admin/v1/boot", nil, &boot); err != nil {
		return err
	}
	if boot.Validate() != nil || boot.Phase != "boot" || boot.RunID != c.runID || boot.ReplicaID != id || (c.studyBoot != "" && boot.BootID != c.studyBoot) {
		return errors.New("foreign replica boot")
	}
	var nonce [16]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return err
	}
	pair := hex.EncodeToString(nonce[:])
	enc := json.NewEncoder(w)
	var previous int64
	send := func(call context.Context, seq int, action string, planned time.Duration, recovery bool) (int, error) {
		cmd := replica.ServiceCommand{Version: 1, RunID: c.runID, ReplicaID: id, BootID: boot.BootID, Sequence: seq, EventID: pair + "-" + action, Action: action}
		raw, err := json.Marshal(cmd)
		if err != nil {
			return 0, err
		}
		row := serviceRecord{Kind: "service_control_v1", Command: cmd, Planned: int64(planned), Recovery: recovery, Send: c.now().Sub(origin).Nanoseconds()}
		var ack replica.ServiceAck
		row.Status, err = c.serviceExchange(call, "PUT", base+"/admin/research/v1/service", raw, &ack)
		row.Receive = c.now().Sub(origin).Nanoseconds()
		if err == nil {
			if ack.Command != cmd || ack.Lower < previous || ack.Applied < ack.Lower || ack.Upper < ack.Applied {
				err = errors.New("service ACK mismatch")
			} else {
				row.Ack = &ack
				previous = ack.Upper
			}
		}
		return row.Status, errors.Join(err, enc.Encode(row))
	}
	start := origin.Add(offset)
	end := start.Add(pauseDuration)
	if err := c.waitUntil(ctx, start); err != nil {
		return err
	}
	if !c.now().Before(end) {
		return errors.New("pause window already elapsed")
	}
	status, err := send(ctx, 1, "pause", offset, false)
	if status == 409 || status == 400 || status == 404 || status == 503 {
		return err
	}
	if err == nil {
		if !c.now().Before(end) {
			err = errors.New("pause ACK missed resume deadline")
		} else {
			err = c.waitUntil(ctx, end)
		}
	}
	// Once pause may have applied, cancellation must not prevent release.
	release, cancel := context.WithTimeout(context.Background(), c.options.Timeout)
	defer cancel()
	_, resumeErr := send(release, 2, "resume", offset+pauseDuration, err != nil)
	if resumeErr != nil {
		resumeErr = fmt.Errorf("verify replica recovery manually: %w", resumeErr)
	}
	return errors.Join(err, resumeErr, ctx.Err())
}

func (c *Controller) studyPause(ctx context.Context, phase runPhaseResult, a *runArtifacts) error {
	if phase.err != nil || phase.anchor.Origin.IsZero() || phase.width < 0 || c.studyBoot == "" {
		return ErrComposeRun
	}
	target := AdminTarget{ID: "replica-4", Origin: c.origins["replica-4"]}
	pair, err := NewController(c.runID, []AdminTarget{target}, ControlOptions{Timeout: c.options.Timeout})
	if err != nil {
		return err
	}
	defer pair.Close()
	pair.studyBoot = c.studyBoot
	f, err := a.file("service-control.jsonl")
	if err != nil {
		return err
	}
	err = pair.RunPausePair(ctx, target.ID, phase.anchor.Origin, 60*time.Second, f)
	return errors.Join(err, f.sync())
}
