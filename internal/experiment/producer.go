package experiment

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
)

var ErrProducerStart = errors.New("producer: invalid configuration, executable or launch")

type ProducerOptions struct {
	RunID                                    string
	Binary, Script, LoadPlanPath, ConfigPath string
	Stdout, Stderr                           io.Writer
	MaxStdoutBytes                           int64
	Record                                   func(ProducerRecord) error
	MonotonicReference                       *MonotonicExecutableReference
}

// NativeProducer owns one child and one private listener. It must not wrap a
// Docker CLI: killing that CLI cannot prove the container has stopped.
type NativeProducer struct {
	clock   *ProducerClock
	command *exec.Cmd
	stream  *producerStream
	cancel  context.CancelFunc
	done    chan struct{}
	result  error // immutable after done closes
}

func validProducerOptions(ctx context.Context, o ProducerOptions) bool {
	_, deadline := ctx.Deadline()
	return deadline && ctx.Err() == nil && validControlID(o.RunID) && o.Stdout != nil && o.Stderr != nil && o.Record != nil && o.MaxStdoutBytes > 0 && o.MaxStdoutBytes <= 1<<40
}
func regularProducerPath(path string) (string, error) {
	if path == "" {
		return "", ErrProducerStart
	}
	p, err := filepath.Abs(path)
	if err != nil {
		return "", ErrProducerStart
	}
	st, err := os.Stat(p)
	if err != nil || !st.Mode().IsRegular() {
		return "", ErrProducerStart
	}
	return p, nil
}

// StartNativeProducer validates the frozen plan before any child launch. Raw
// writers and Record must provide bounded IO and outlive Wait/Close.
func StartNativeProducer(ctx context.Context, o ProducerOptions) (*NativeProducer, error) {
	if !validProducerOptions(ctx, o) {
		return nil, ErrProducerStart
	}
	binary, err := exec.LookPath(o.Binary)
	if err != nil {
		return nil, ErrProducerStart
	}
	binary, err = regularProducerPath(binary)
	if err != nil {
		return nil, err
	}
	if o.MonotonicReference != nil {
		reference := *o.MonotonicReference
		o.MonotonicReference = &reference
		if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" || binary != reference.Path {
			return nil, ErrProducerStart
		}
		if err := reference.Check(); err != nil {
			return nil, errors.Join(ErrProducerStart, err)
		}
	}
	script, err := regularProducerPath(o.Script)
	if err != nil {
		return nil, err
	}
	path, err := regularProducerPath(o.LoadPlanPath)
	if err != nil {
		return nil, err
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, ErrProducerStart
	}
	raw, readErr := io.ReadAll(io.LimitReader(f, (1<<20)+1))
	closeErr := f.Close()
	v, parseErr := strictJSON(raw)
	if readErr != nil || closeErr != nil || len(raw) > 1<<20 || parseErr != nil || schemas.Validate("load-plan", v) != nil {
		return nil, ErrProducerStart
	}
	m, ok := v.(map[string]any)
	if !ok || m["run_id"] != o.RunID {
		return nil, ErrProducerStart
	}
	configPath, err := regularProducerPath(o.ConfigPath)
	if err != nil {
		return nil, err
	}
	f, err = os.Open(configPath)
	if err != nil {
		return nil, ErrProducerStart
	}
	raw, readErr = io.ReadAll(io.LimitReader(f, 4097))
	closeErr = f.Close()
	v, parseErr = strictJSON(raw)
	empty, emptyOK := v.(map[string]any)
	if readErr != nil || closeErr != nil || len(raw) > 4096 || parseErr != nil || !emptyOK || len(empty) != 0 {
		return nil, ErrProducerStart
	}
	env := producerEnvironment()
	versionCtx, versionCancel := context.WithTimeout(ctx, 5*time.Second)
	stdout := &boundedDockerOutput{limit: 4096, cancel: versionCancel}
	stderr := &boundedDockerOutput{limit: 4096, cancel: versionCancel}
	version := exec.CommandContext(versionCtx, binary, "version")
	version.Env, version.Stdout, version.Stderr, version.WaitDelay = env, stdout, stderr, time.Second
	err = version.Run()
	versionCancel()
	versionOK := strings.HasPrefix(stdout.buffer.String(), "k6 v2.3.0 ")
	if o.MonotonicReference != nil {
		versionOK = stdout.buffer.String() == o.MonotonicReference.ReportedVersion
	}
	if err != nil || stdout.overflow || stderr.overflow || !versionOK {
		return nil, ErrProducerStart
	}
	args := []string{"run", "--config", configPath, "--quiet", "--no-usage-report", "--new-machine-readable-summary=false", "--log-format=json", "--log-output=stdout", script}
	env = append(env, "ARR_LOAD_PLAN="+path)
	return startProducer(ctx, o, binary, args, env)
}

func producerEnvironment() []string {
	var env []string
	// No inherited K6_*, ARR_*, proxy, cloud or credential settings.
	for _, key := range []string{"PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL", "TZ"} {
		if value, ok := os.LookupEnv(key); ok {
			env = append(env, key+"="+value)
		}
	}
	return env
}

func startProducer(parent context.Context, o ProducerOptions, binary string, args, env []string) (*NativeProducer, error) {
	if !validProducerOptions(parent, o) {
		return nil, ErrProducerStart
	}
	if o.MonotonicReference != nil {
		reference := *o.MonotonicReference
		o.MonotonicReference = &reference
		if binary != reference.Path {
			return nil, ErrProducerStart
		}
		if err := reference.Check(); err != nil {
			return nil, errors.Join(ErrProducerStart, err)
		}
	}
	ctx, cancel := context.WithCancel(parent)
	launch := time.Now()
	var clock *ProducerClock
	var err error
	if o.MonotonicReference != nil {
		clock, err = NewMonotonicProducerClock(o.RunID, launch)
	} else {
		clock, err = NewProducerClock(o.RunID, launch)
	}
	if err != nil {
		cancel()
		return nil, err
	}
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		cancel()
		return nil, ErrProducerStart
	}
	server := &http.Server{Handler: clock, ReadHeaderTimeout: time.Second, ReadTimeout: 2 * time.Second, WriteTimeout: 2 * time.Second, IdleTimeout: time.Second, MaxHeaderBytes: 8 << 10, BaseContext: func(net.Listener) context.Context { return ctx }}
	served := make(chan error, 1)
	go func() { served <- server.Serve(listener) }()
	p := &NativeProducer{clock: clock, cancel: cancel, done: make(chan struct{})}
	p.stream = newProducerStream(o.RunID, o.MaxStdoutBytes, o.Stdout, o.Record, cancel)
	if o.MonotonicReference != nil {
		p.stream = newMonotonicProducerStream(o.RunID, o.MaxStdoutBytes, o.Stdout, o.Record, cancel)
	}
	stderr := &producerStderr{raw: o.Stderr, cancel: cancel}
	command := exec.CommandContext(ctx, binary, args...)
	endpoint := "http://" + listener.Addr().String() + "/clock/v1/probe"
	if o.MonotonicReference != nil {
		endpoint = "http://" + listener.Addr().String() + "/clock/v1/monotonic-probe"
		env = append(append([]string(nil), env...), "ARR_MONOTONIC_BOUND=1")
	}
	command.Env = append(append([]string(nil), env...), "ARR_CLOCK_ENDPOINT="+endpoint)
	command.Stdout, command.Stderr, command.WaitDelay = p.stream, stderr, time.Second
	p.command = command
	if err := command.Start(); err != nil {
		cancel()
		_ = server.Close()
		<-served
		return nil, ErrProducerStart
	}
	go func() {
		err := command.Wait()
		// Writers finish before Wait returns; no races with mutable parser state.
		if err == nil {
			err = p.stream.finish()
		}
		contextErr := ctx.Err()
		p.result = errors.Join(err, p.stream.err, stderr.err, contextErr)
		cancel()
		// Join bounded probe handlers as well as Serve. Listener closure alone
		// would not prove that active HTTP handlers had returned.
		shutdownCtx, shutdownCancel := context.WithTimeout(context.Background(), 3*time.Second)
		shutdownErr := server.Shutdown(shutdownCtx)
		shutdownCancel()
		if shutdownErr != nil {
			_ = server.Close()
			p.result = errors.Join(p.result, shutdownErr)
		}
		serveErr := <-served
		if !errors.Is(serveErr, http.ErrServerClosed) {
			p.result = errors.Join(p.result, serveErr)
		}
		if o.MonotonicReference != nil {
			p.result = errors.Join(p.result, o.MonotonicReference.Check())
		}
		close(p.done)
	}()
	return p, nil
}

type producerStderr struct {
	raw    io.Writer
	bytes  int
	cancel func()
	err    error
}

func (s *producerStderr) Write(p []byte) (int, error) {
	if s.err != nil {
		return 0, s.err
	}
	if len(p) > (16<<10)-s.bytes {
		s.err = ErrProducerOutput
		s.cancel()
		return 0, s.err
	}
	n, err := s.raw.Write(p)
	s.bytes += n
	if err == nil && n != len(p) {
		err = io.ErrShortWrite
	}
	if err != nil {
		s.err = err
		s.cancel()
	}
	return n, err
}
func (p *NativeProducer) Clock() *ProducerClock { return p.clock }
func (p *NativeProducer) completedError() error {
	select {
	case <-p.done:
		return p.result
	default:
		return nil
	}
}
func (p *NativeProducer) AwaitAnchor(ctx context.Context) (ProducerObservation, error) {
	if p.clock != nil && p.clock.monotonicSource {
		return ProducerObservation{}, ErrProducerOutput
	}
	return awaitProducerSource(ctx, p.done, p.stream.anchor, p.completedError)
}
func (p *NativeProducer) AwaitMonotonicAnchor(ctx context.Context) (MonotonicProducerObservation, error) {
	if p.clock == nil || !p.clock.monotonicSource || p.stream.monotonicAnchor == nil {
		return MonotonicProducerObservation{}, ErrProducerOutput
	}
	return awaitProducerSource(ctx, p.done, p.stream.monotonicAnchor, p.completedError)
}
func awaitProducerSource[T any](ctx context.Context, done <-chan struct{}, source <-chan T, completedError func() error) (T, error) {
	var zero T
	if err := completedError(); err != nil {
		return zero, err
	}
	select {
	case a := <-source:
		if err := completedError(); err != nil {
			return zero, err
		}
		return a, nil
	case <-ctx.Done():
		return zero, ctx.Err()
	case <-done:
		if err := completedError(); err != nil {
			return zero, err
		}
		select {
		case a := <-source:
			return a, nil
		default:
		}
		return zero, ErrProducerOutput
	}
}
func (p *NativeProducer) Wait(ctx context.Context) error {
	select {
	case <-p.done:
		return p.result
	default:
	}
	select {
	case <-p.done:
		return p.result
	case <-ctx.Done():
		return ctx.Err()
	}
}
func (p *NativeProducer) Close() error {
	select {
	case <-p.done:
		return p.result
	default:
	}
	p.cancel()
	<-p.done
	return p.result
}

var _ io.Writer = (*producerStream)(nil)
var _ io.Writer = (*producerStderr)(nil)
