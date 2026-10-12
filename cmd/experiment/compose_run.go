package main

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"io"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/experiment"
)

func composeRunCommand(parent context.Context, args []string, output io.Writer) error {
	f := flag.NewFlagSet("experiment run-compose", flag.ContinueOnError)
	f.SetOutput(output)
	resolution := f.String("resolution", "", "strict file emitted by resolve; process events supported")
	directory := f.String("output", "", "new artifact directory; parent must exist")
	sourceRoot := f.String("source-root", ".", "checkout containing load, infra/images.lock.json and Grafana provisioning")
	contextName := f.String("context", "", "explicit local Docker context")
	appImage := f.String("app-image", "", "already built inspected sha256 image ID; source proof remains separate")
	purpose := f.String("purpose", "", "functional only until scientific prerequisite gates")
	auxCPU := f.String("aux-cpus", "", "explicit CPU set for clock relay/Prometheus/Grafana")
	auxMemory := f.Int("aux-memory-mb", 512, "auxiliary memory request MiB")
	auxGOMAX := f.Int("aux-gomaxprocs", 1, "auxiliary GOMAXPROCS request")
	uid, gid := 65532, 65532
	if os.Getuid() > 0 && os.Getgid() > 0 {
		uid, gid = os.Getuid(), os.Getgid()
	}
	appUID := f.Int("uid", uid, "nonroot application UID; defaults to host user on Linux")
	appGID := f.Int("gid", gid, "nonroot application GID")
	timeout := f.Duration("timeout", 5*time.Minute, "execution deadline (0,15min]; teardown additional")
	adminTimeout := f.Duration("admin-timeout", time.Second, "admin request deadline (0,5s]")
	dockerTimeout := f.Duration("docker-timeout", 5*time.Second, "Docker metadata command deadline (0,5s]")
	cleanupTimeout := f.Duration("cleanup-timeout", 3*time.Minute, "each collection/deletion stage deadline (0,5min]")
	budget := f.Int64("artifact-budget-bytes", 64<<20, "retained payload budget including receipt reserve; staging quota separate")
	if err := f.Parse(args); err != nil {
		return err
	}
	if f.NArg() != 0 || *resolution == "" || *directory == "" || *contextName == "" || *appImage == "" || *auxCPU == "" || *purpose != "functional" || *timeout <= 0 || *timeout > 15*time.Minute || *adminTimeout <= 0 || *adminTimeout > 5*time.Second || *dockerTimeout <= 0 || *dockerTimeout > 5*time.Second || *cleanupTimeout <= 0 || *cleanupTimeout > 5*time.Minute || *budget < 64<<10 || *budget > 1<<40 {
		return errors.New("run-compose requires functional purpose, resolution/output/context/app-image/aux-cpus and bounded time/storage")
	}
	if err := parent.Err(); err != nil {
		return err
	}
	r, err := experiment.LoadComposeResolutionFile(*resolution)
	if err != nil {
		return err
	}
	root, err := filepath.Abs(*sourceRoot)
	if err != nil {
		return err
	}
	dir, err := filepath.Abs(*directory)
	if err != nil {
		return err
	}
	images, err := loadComposeImages(filepath.Join(root, "infra", "images.lock.json"))
	if err != nil {
		return err
	}
	var nonce [6]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return err
	}
	ports, release, err := reserveComposePorts(r.Config.Replicas.Count + 5)
	if err != nil {
		return err
	}
	defer release()
	n := r.Config.Replicas.Count
	deployment := experiment.ComposeDeploymentOptions{Project: "arr-run-" + hex.EncodeToString(nonce[:]), Directory: dir, SourceRoot: root, AppImage: *appImage, Images: images,
		ReplicaAdminPorts: ports[:n], RouterPort: ports[n], RouterAdminPort: ports[n+1], ClockPort: ports[n+2], PrometheusPort: ports[n+3], GrafanaPort: ports[n+4],
		AuxiliaryResources: experiment.ResourceConfig{CPUs: *auxCPU, MemoryMB: *auxMemory, GOMAXPROCS: *auxGOMAX}, AppUID: *appUID, AppGID: *appGID, Lifetime: *timeout}
	if _, err := experiment.BuildComposeDeployment(r.Config, r.LoadPlan.RunID, deployment); err != nil {
		return err
	}
	if err := release(); err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(parent, *timeout)
	defer cancel()
	receipt, runErr := experiment.RunCompose(ctx, r, experiment.ComposeRunOptions{Deployment: deployment, Context: *contextName, Purpose: *purpose,
		ArtifactBudgetBytes: *budget, AdminTimeout: *adminTimeout, DockerTimeout: *dockerTimeout, CleanupTimeout: *cleanupTimeout})
	if receipt.Kind != "" {
		return errors.Join(runErr, json.NewEncoder(output).Encode(receipt))
	}
	return runErr
}

func reserveComposePorts(count int) ([]uint16, func() error, error) {
	if count < 6 || count > 133 {
		return nil, nil, experiment.ErrComposeDeployment
	}
	var listeners []net.Listener
	var once sync.Once
	var closeErr error
	release := func() error {
		once.Do(func() {
			for _, l := range listeners {
				closeErr = errors.Join(closeErr, l.Close())
			}
		})
		return closeErr
	}
	ports := make([]uint16, 0, count)
	for range count {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			return nil, nil, errors.Join(err, release())
		}
		listeners = append(listeners, l)
		ports = append(ports, uint16(l.Addr().(*net.TCPAddr).Port))
	}
	return ports, release, nil
}

var lockedImageReference = regexp.MustCompile(`^[a-z0-9][a-z0-9./_-]{0,199}@sha256:[0-9a-f]{64}$`)

func loadComposeImages(path string) (experiment.ComposeImages, error) {
	var images experiment.ComposeImages
	f, err := os.Open(path)
	if err != nil {
		return images, err
	}
	stat, statErr := f.Stat()
	raw, readErr := io.ReadAll(io.LimitReader(f, experiment.MaxConfigBytes+1))
	closeErr := f.Close()
	if statErr != nil || !stat.Mode().IsRegular() || readErr != nil || closeErr != nil || len(raw) > experiment.MaxConfigBytes || !utf8.Valid(raw) {
		return images, errors.New("invalid bounded image lock file")
	}
	var lock struct {
		SchemaVersion int                        `json:"schema_version"`
		VerifiedAt    string                     `json:"verified_at"`
		Platform      string                     `json:"platform"`
		Verification  string                     `json:"verification"`
		Images        map[string]json.RawMessage `json:"images"`
	}
	if err := contracts.DecodeStrict(raw, &lock); err != nil {
		return images, err
	}
	if lock.SchemaVersion != 1 || lock.Platform != "linux/amd64" || lock.VerifiedAt == "" || lock.Verification == "" || len(lock.Images) != 5 {
		return images, errors.New("unsupported image lock")
	}
	refs := map[string]string{}
	for _, name := range []string{"builder", "runtime", "k6", "prometheus", "grafana"} {
		var entry struct {
			Tag       string `json:"tag"`
			Reference string `json:"reference"`
		}
		if err := contracts.DecodeStrict(lock.Images[name], &entry); err != nil {
			return images, err
		}
		if entry.Tag == "" || !lockedImageReference.MatchString(entry.Reference) {
			return images, errors.New("image lock entry must contain tag and pinned reference")
		}
		refs[name] = entry.Reference
	}
	return experiment.ComposeImages{Generator: refs["k6"], Prometheus: refs["prometheus"], Grafana: refs["grafana"]}, nil
}
