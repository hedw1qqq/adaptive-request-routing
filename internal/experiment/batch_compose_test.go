package experiment

import (
	"context"
	"net"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"testing"
	"time"
)

func batchComposeFixture(t *testing.T) (BatchAssignment, ComposeBatchOptions, []uint16) {
	t.Helper()
	c, deployment := deploymentFixture(t)
	r, err := ResolveLoad(c, ResolveOptions{RunID: "batch_adapter", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	a := BatchAssignment{RunID: "batch_adapter", Project: deployment.Project, Directory: deployment.Directory, Resolution: r, Limits: BatchRunLimits{RunTimeoutMS: 600000, CleanupTimeoutMS: 30000, ArtifactBudgetBytes: 1 << 20}}
	o := ComposeBatchOptions{SourceRoot: deployment.SourceRoot, AppImage: deployment.AppImage, Images: deployment.Images, Context: "desktop-linux", AuxiliaryResources: deployment.AuxiliaryResources, AppUID: deployment.AppUID, AppGID: deployment.AppGID, AdminTimeout: time.Second, DockerTimeout: time.Second}
	return a, o, []uint16{12001, 12002, 12003, 12004, 12005, 12006, 12007, 12008, 12009}
}

func TestBatchComposeProjectionUsesAssignedLimitsAndIdentity(t *testing.T) {
	a, o, ports := batchComposeFixture(t)
	r, err := composeBatchRunOptions(a, o, ports)
	if err != nil {
		t.Fatal(err)
	}
	if r.Deployment.Project != a.Project || r.Deployment.Directory != a.Directory || r.Deployment.Lifetime != 600*time.Second || r.CleanupTimeout != 30*time.Second || r.ArtifactBudgetBytes != 1<<20 || !reflect.DeepEqual(r.Deployment.ReplicaAdminPorts, ports[:4]) {
		t.Fatal("assignment boundary lost", r)
	}
	ports[0] = 33333
	if r.Deployment.ReplicaAdminPorts[0] != 12001 {
		t.Fatal("mutable ports leaked")
	}
	if _, err := os.Stat(a.Directory); !os.IsNotExist(err) {
		t.Fatal("pure projection touched output", err)
	}
}

func TestBatchComposeProjectionRejectsMalformedAssignments(t *testing.T) {
	for _, mode := range []string{"run_id", "timeout", "extent", "cleanup", "budget", "ports", "context", "admin"} {
		t.Run(mode, func(t *testing.T) {
			a, o, ports := batchComposeFixture(t)
			switch mode {
			case "run_id":
				a.RunID = "foreign"
			case "timeout":
				a.Limits.RunTimeoutMS = 900001
			case "extent":
				a.Limits.RunTimeoutMS = 1
			case "cleanup":
				a.Limits.CleanupTimeoutMS = 0
			case "budget":
				a.Limits.ArtifactBudgetBytes = 1
			case "ports":
				ports = ports[:8]
			case "context":
				o.Context = ""
			case "admin":
				o.AdminTimeout = 6 * time.Second
			}
			if _, err := composeBatchRunOptions(a, o, ports); err == nil {
				t.Fatal("malformed assignment accepted", mode)
			}
			if _, err := os.Stat(a.Directory); !os.IsNotExist(err) {
				t.Fatal("invalid projection created output")
			}
		})
	}
}

func TestComposePortReservationHeldAndReleased(t *testing.T) {
	ports, release, err := ReserveComposePorts(9)
	if err != nil {
		t.Fatal(err)
	}
	defer release()
	seen := map[uint16]bool{}
	for _, p := range ports {
		if p == 0 || seen[p] {
			t.Fatal("duplicate port")
		}
		seen[p] = true
		l, e := net.Listen("tcp", net.JoinHostPort("127.0.0.1", strconv.Itoa(int(p))))
		if e == nil {
			l.Close()
			t.Fatal("reservation not held")
		}
	}
	if err := release(); err != nil {
		t.Fatal(err)
	}
	if err := release(); err != nil {
		t.Fatal("not idempotent", err)
	}
}

func TestBatchComposeCanceledContextDoesNotCreateOutput(t *testing.T) {
	a, o, _ := batchComposeFixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := ComposeBatchInvoke(o)(ctx, a); err == nil {
		t.Fatal("canceled invocation accepted")
	}
	if _, err := os.Stat(filepath.Clean(a.Directory)); !os.IsNotExist(err) {
		t.Fatal("canceled invocation created output")
	}
}
