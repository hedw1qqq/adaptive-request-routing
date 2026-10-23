package experiment

import (
	"context"
	"io"
	"testing"
)

func TestDockerMonotonicSourceModeAndStrictCommand(t *testing.T) {
	for _, mode := range []string{"complete", "wrong_command", "unknown_source"} {
		t.Run(mode, func(t *testing.T) {
			o, f := generatorFixture()
			o.ClockSource = monotonicProducerSource
			f.state.Path = "/arr-k6"
			f.state.Args = monotonicGeneratorArgs()
			if mode == "wrong_command" {
				f.state.Args = generatorArgs()
			}
			if mode == "unknown_source" {
				o.ClockSource = "other"
			}
			a, s := monoStreamFixture(t)
			p, err := newDockerProducer(generatorContext(t), o, f.invoke, func(ctx context.Context, args []string, out, stderr io.Writer) error {
				_, err := io.WriteString(out, a+s)
				f.complete()
				return err
			})
			if mode != "complete" {
				starts, _, _ := f.counts()
				if err == nil || starts != 0 {
					t.Fatal("bad source mutated container", err, starts)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			defer p.Close()
			if _, err := p.AwaitAnchor(context.Background()); err == nil {
				t.Fatal("wrong source await accepted")
			}
			source, err := p.AwaitMonotonicAnchor(context.Background())
			if err != nil || source.Source.EpochID != monoTestEpoch {
				t.Fatal(source, err)
			}
			if err := p.Wait(context.Background()); err != nil {
				t.Fatal(err)
			}
		})
	}
}
