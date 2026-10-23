package experiment

import (
	"context"
	"path/filepath"
	"strings"
	"time"
)

func runReferenceShape(r *MonotonicExecutableReference) bool {
	if r == nil {
		return true
	}
	if r.Kind != "custom_monotonic_k6_reference" || r.ClockSource != monotonicProducerSource || r.SourceVerified || r.Bytes < 4 || r.Bytes > 128<<20 || len(r.SHA256) != 64 || len(r.DescriptorSHA256) != 64 || r.BaseK6Commit != "e0887846143ab176d4b5483c9d52cf3b3e009f1a" || r.GoVersion != "go version go1.27.2 linux/amd64" {
		return false
	}
	for _, path := range []string{r.Path, r.DescriptorPath} {
		if !filepath.IsAbs(path) || filepath.Clean(path) != path || strings.ContainsAny(path, "\x00\r\n$") {
			return false
		}
	}
	return r.DescriptorPath == filepath.Join(filepath.Dir(r.Path), "report.json")
}

func copyRunReference(r *MonotonicExecutableReference) (*MonotonicExecutableReference, error) {
	if r == nil {
		return nil, nil
	}
	copy := *r
	if !runReferenceShape(&copy) {
		return nil, ErrMonotonicProducerReference
	}
	if err := copy.Check(); err != nil {
		return nil, err
	}
	return &copy, nil
}

type runSourceProducer interface {
	AwaitAnchor(context.Context) (ProducerObservation, error)
	AwaitMonotonicAnchor(context.Context) (MonotonicProducerObservation, error)
}

type runPhaseResult struct {
	anchor TimeAnchor
	width  int64
	err    error
}

// Await preserves the typed source. Only the already-bound host anchor/width
// are normalized for the shared phase/producer monitor; raw timestamps are not.
func awaitRunPhase(ctx context.Context, p runSourceProducer, c *Controller, clock *ProducerClock, mono bool, warmup time.Duration) (func(context.Context) runPhaseResult, error) {
	if mono {
		source, err := p.AwaitMonotonicAnchor(ctx)
		if err != nil {
			return nil, err
		}
		return func(ctx context.Context) runPhaseResult {
			b, _, err := c.RunMonotonicProducerEvents(ctx, clock, source.Source, source.Receipt, warmup)
			return runPhaseResult{b.Anchor, b.ConditionalIntervalWidthNS, err}
		}, nil
	}
	source, err := p.AwaitAnchor(ctx)
	if err != nil {
		return nil, err
	}
	return func(ctx context.Context) runPhaseResult {
		b, _, err := c.RunProducerEvents(ctx, clock, source.Source, source.Receipt, warmup)
		return runPhaseResult{b.Anchor, b.ConditionalIntervalWidthNS, err}
	}, nil
}

func enableRunReference(a *runArtifacts, reference *MonotonicExecutableReference) error {
	if reference == nil {
		return nil
	}
	for _, name := range []string{"producer-reference.json", "producer-monotonic-anchor.json", "producer-monotonic-binding.json"} {
		a.allowed[name] = true
	}
	return a.writeJSON("producer-reference.json", reference, true)
}
