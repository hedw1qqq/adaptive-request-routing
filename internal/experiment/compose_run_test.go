package experiment

import (
	"context"
	"os"
	"testing"
	"time"
)

func TestRunComposeInvalidBeforeArtifacts(t *testing.T) {
	c, o := deploymentFixture(t)
	r, err := ResolveLoad(c, ResolveOptions{RunID: "compose_run", Endpoint: "http://router:8080/v1/work", WarmupSeconds: 1, DrainSeconds: 5})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	options := ComposeRunOptions{Deployment: o, Context: "default", Purpose: "functional", ArtifactBudgetBytes: 64 << 20, AdminTimeout: time.Second, DockerTimeout: time.Second, CleanupTimeout: time.Minute}
	for _, change := range []func(*ComposeRunOptions){
		func(o *ComposeRunOptions) { o.Purpose = "confirmatory" },
		func(o *ComposeRunOptions) { o.Context = "bad context" },
		func(o *ComposeRunOptions) { o.ArtifactBudgetBytes = 1 },
		func(o *ComposeRunOptions) { o.CleanupTimeout = 0 },
	} {
		bad := options
		change(&bad)
		if _, err := RunCompose(ctx, r, bad); err == nil {
			t.Fatal("invalid execution accepted")
		}
		if _, err := os.Stat(o.Directory); !os.IsNotExist(err) {
			t.Fatal("invalid execution created artifacts")
		}
	}
}
