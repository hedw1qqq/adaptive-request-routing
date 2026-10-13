package experiment

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestComposeGeneratorUsesOwnedSnapshot(t *testing.T) {
	c, o := deploymentFixture(t)
	d, err := BuildComposeDeployment(c, "snapshot_input", o)
	if err != nil {
		t.Fatal(err)
	}
	want := filepath.ToSlash(filepath.Join(o.Directory, "input", "load"))
	if !bytes.Contains(d.JSON, []byte(want)) {
		t.Fatal("generator still mounts external mutable source")
	}
	if err := os.MkdirAll(filepath.Join(o.SourceRoot, "load"), 0755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"core.mjs", "workload.mjs"} {
		if err := os.WriteFile(filepath.Join(o.SourceRoot, "load", name), []byte("original "+name), 0600); err != nil {
			t.Fatal(err)
		}
	}
	a, err := newRunArtifacts(o.Directory, 4<<20)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _, _ = a.closePayloads() })
	if err := os.Mkdir(filepath.Join(a.directory, "input"), 0755); err != nil {
		t.Fatal(err)
	}
	inputs, err := prepareComposeGenerator(a, o.SourceRoot)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(o.SourceRoot, "load", "core.mjs"), []byte("source changed"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := verifyComposeGenerator(a, inputs); err != nil {
		t.Fatal("source mutation changed captured inputs", err)
	}
	if runtime.GOOS != "windows" {
		info, err := os.Stat(filepath.Join(a.directory, "input", "load", "core.mjs"))
		if err != nil || info.Mode().Perm() != 0644 {
			t.Fatal("readable copy permissions", info, err)
		}
		info, err = os.Stat(filepath.Join(a.directory, "generator-core.mjs"))
		if err != nil || info.Mode().Perm() != 0600 {
			t.Fatal("private payload permissions", info, err)
		}
	}
	if err := os.WriteFile(filepath.Join(a.directory, "input", "load", "core.mjs"), []byte("input corrupted"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := verifyComposeGenerator(a, inputs); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("consumed script mutation accepted", err)
	}
}

func TestComposeGeneratorRejectsMissingEmptyOversizedInput(t *testing.T) {
	for _, size := range []int{-1, 0, (1 << 20) + 1} {
		t.Run(fmt.Sprint(size), func(t *testing.T) {
			root := t.TempDir()
			if err := os.Mkdir(filepath.Join(root, "load"), 0755); err != nil {
				t.Fatal(err)
			}
			if size >= 0 {
				if err := os.WriteFile(filepath.Join(root, "load", "core.mjs"), bytes.Repeat([]byte("x"), size), 0600); err != nil {
					t.Fatal(err)
				}
			}
			a, err := newRunArtifacts(filepath.Join(root, "run"), 4<<20)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _, _ = a.closePayloads() })
			if err := os.Mkdir(filepath.Join(a.directory, "input"), 0755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(root, "load", "workload.mjs"), []byte("valid counterpart"), 0600); err != nil {
				t.Fatal(err)
			}
			if _, err := prepareComposeGenerator(a, root); err == nil {
				t.Fatal("invalid source input accepted")
			}
		})
	}
}

func TestGeneratorScriptSymlinkRejected(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "target.mjs")
	if err := os.WriteFile(target, []byte("valid bytes"), 0600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link.mjs")
	if err := os.Symlink(target, link); err != nil {
		t.Skip("host symlink unavailable")
	}
	if _, err := readGeneratorScript(link); !errors.Is(err, ErrRunArtifacts) {
		t.Fatal("symlink accepted", err)
	}
}
