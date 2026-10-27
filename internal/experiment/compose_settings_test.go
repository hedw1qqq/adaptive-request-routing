package experiment

import (
	"context"
	"encoding/json"
	"errors"
	"slices"
	"strings"
	"testing"
)

func settingsFixture(t *testing.T) (composeServiceSettings, composeActualSettings) {
	t.Helper()
	c, o := deploymentFixture(t)
	d, err := BuildComposeDeployment(c, "settings_run", o)
	if err != nil {
		t.Fatal(err)
	}
	var spec struct {
		Services map[string]composeServiceSettings
	}
	if err := json.Unmarshal(d.JSON, &spec); err != nil {
		t.Fatal(err)
	}
	w := spec.Services["router"]
	a := composeActualSettings{Entrypoint: append([]string(nil), w.Entrypoint...), Command: append([]string(nil), w.Command...), CPUs: w.CPUs, MemoryBytes: w.MemoryBytes, PIDsLimit: w.PIDsLimit, User: w.User, ReadOnly: w.ReadOnly, Env: []string{"GOMAXPROCS=" + w.Environment["GOMAXPROCS"], "UNRELATED_PRIVATE=value"}, Networks: map[string]json.RawMessage{o.Project + "-data": json.RawMessage(`{}`)}, Ports: map[string][]DockerPortBinding{"8080/tcp": {{HostIP: "127.0.0.1", HostPort: "12005"}}, "9080/tcp": {{HostIP: "127.0.0.1", HostPort: "12006"}}}}
	for _, m := range w.Volumes {
		a.Mounts = append(a.Mounts, composeMount{Type: m.Type, Source: m.Source, Destination: m.Target, RW: !m.ReadOnly})
	}
	a.Bandwidth = json.RawMessage(`{"nano_cpus":0,"quota_us":0,"period_us":0}`)
	return w, a
}

func TestComposeSettingsImageIdentityBridge(t *testing.T) {
	p, _, ctx := composeOwnerModel(t)
	if err := p.Create(ctx); err != nil {
		t.Fatal(err)
	}
	_, actual := settingsFixture(t)
	var spec struct {
		Services map[string]composeServiceSettings
	}
	if err := json.Unmarshal(p.deployment.JSON, &spec); err != nil {
		t.Fatal(err)
	}
	w := spec.Services["router"]
	actual.Entrypoint, actual.Command = slices.Clone(w.Entrypoint), slices.Clone(w.Command)
	actual.ImageID = p.expected["router"]
	invoke := p.daemon.invoke
	p.daemon.invoke = func(ctx context.Context, args []string) ([]byte, error) {
		if strings.Contains(strings.Join(args, " "), ".Config.Entrypoint") {
			return json.Marshal(actual)
		}
		return invoke(ctx, args)
	}
	snapshot, err := p.VerifySettings(ctx, "router")
	if err != nil || snapshot.ImageID != actual.ImageID || !slices.Equal(snapshot.Entrypoint, w.Entrypoint) ||
		!slices.Equal(snapshot.Command, w.Command) || snapshot.ContainerID != p.containers["router"] {
		t.Fatal(snapshot, err)
	}
	actual.ImageID = "sha256:" + strings.Repeat("f", 64)
	if _, err := p.VerifySettings(ctx, "router"); !errors.Is(err, ErrComposeOwnership) {
		t.Fatal("second image inspection mismatch accepted", err)
	}
}

func TestComposeSettingsRejectsAppExecutionOverrides(t *testing.T) {
	for _, field := range []string{"entrypoint", "command", "binary_mount", "root_mount"} {
		t.Run(field, func(t *testing.T) {
			w, a := settingsFixture(t)
			switch field {
			case "entrypoint":
				a.Entrypoint = []string{"/other"}
			case "command":
				a.Command = []string{"--wrong-run"}
			case "binary_mount":
				a.Mounts = append(a.Mounts, composeMount{Type: "volume", Destination: "/router"})
			case "root_mount":
				a.Mounts = append(a.Mounts, composeMount{Type: "tmpfs", Destination: "/"})
			}
			if _, err := verifyComposeSettings("arr-run-0123456789ab", w, a); err == nil {
				t.Fatal("app execution override accepted")
			}
		})
	}
}

func TestComposeSettingsRejectsChangedSurfaces(t *testing.T) {
	for _, change := range []func(*composeActualSettings){
		func(a *composeActualSettings) { a.CPUs = "4095" },
		func(a *composeActualSettings) { a.MemoryBytes = 1 },
		func(a *composeActualSettings) { a.PIDsLimit = 0 },
		func(a *composeActualSettings) { a.User = "0:0" },
		func(a *composeActualSettings) { a.ReadOnly = false },
		func(a *composeActualSettings) { a.Env = append(a.Env, "GOMAXPROCS=9") },
		func(a *composeActualSettings) { a.Networks["foreign"] = json.RawMessage(`{}`) },
		func(a *composeActualSettings) { a.Ports["9080/tcp"][0].HostIP = "0.0.0.0" },
		func(a *composeActualSettings) { a.Ports["9080/tcp"][0].HostPort = "13000" },
		func(a *composeActualSettings) { a.Mounts[0].RW = true },
		func(a *composeActualSettings) { a.Mounts[0].Destination = "/wrong" },
	} {
		w, a := settingsFixture(t)
		change(&a)
		if _, err := verifyComposeSettings("arr-run-0123456789ab", w, a); err == nil {
			t.Fatal("changed settings accepted")
		}
	}
}

func TestComposeSettingsKeepsPrivateEnvOutOfSnapshot(t *testing.T) {
	w, a := settingsFixture(t)
	s, err := verifyComposeSettings("arr-run-0123456789ab", w, a)
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(s)
	if string(raw) == "" || s.EnvGOMAXPROCS != w.Environment["GOMAXPROCS"] || !s.SourcePathsMatch {
		t.Fatal(s)
	}
	var snapshot map[string]any
	_ = json.Unmarshal(raw, &snapshot)
	if _, ok := snapshot["env"]; ok {
		t.Fatal("full environment exposed")
	}
	a.Mounts[0].Source = "/provider/path/translation"
	s, err = verifyComposeSettings("arr-run-0123456789ab", w, a)
	if err != nil || s.SourcePathsMatch {
		t.Fatal("provider path must remain explicitly unverified", s, err)
	}
}

func withBandwidth(t *testing.T, a composeActualSettings, raw string) composeActualSettings {
	t.Helper()
	b, err := json.Marshal(a)
	if err != nil {
		t.Fatal(err)
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(b, &fields); err != nil {
		t.Fatal(err)
	}
	if raw == "" {
		delete(fields, "cpu_bandwidth")
	} else {
		fields["cpu_bandwidth"] = json.RawMessage(raw)
	}
	b, err = json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	var decoded composeActualSettings
	if err := json.Unmarshal(b, &decoded); err != nil {
		t.Fatal(err)
	}
	return decoded
}

func TestComposeSettingsBandwidthRejectsMissingMalformedAndLimited(t *testing.T) {
	for _, raw := range []string{"", `null`, `{}`, `{"nano_cpus":0,"quota_us":0}`, `{"nano_cpus":null,"quota_us":0,"period_us":0}`,
		`{"nano_cpus":true,"quota_us":0,"period_us":0}`, `{"nano_cpus":0.0,"quota_us":0,"period_us":0}`,
		`{"nano_cpus":0,"quota_us":0,"period_us":0,"extra":0}`, `{"Nano_Cpus":0,"quota_us":0,"period_us":0}`,
		`{"nano_cpus":0,"nano_cpus":1,"quota_us":0,"period_us":0}`, `{"nano_cpus":1000000000,"quota_us":0,"period_us":0}`,
		`{"nano_cpus":0,"quota_us":100000,"period_us":100000}`, `{"nano_cpus":0,"quota_us":-2,"period_us":0}`,
		`{"nano_cpus":0,"quota_us":0,"period_us":-1}`} {
		t.Run(raw, func(t *testing.T) {
			w, a := settingsFixture(t)
			a = withBandwidth(t, a, raw)
			if _, err := verifyComposeSettings("arr-run-0123456789ab", w, a); !errors.Is(err, ErrComposeOwnership) {
				t.Fatal("unverified bandwidth accepted", err)
			}
		})
	}
}

func TestComposeSettingsBandwidthSnapshotPreservesUnlimitedRepresentation(t *testing.T) {
	for _, raw := range []string{`{"nano_cpus":0,"quota_us":0,"period_us":0}`, `{"nano_cpus":0,"quota_us":-1,"period_us":100000}`} {
		w, a := settingsFixture(t)
		a = withBandwidth(t, a, raw)
		s, err := verifyComposeSettings("arr-run-0123456789ab", w, a)
		if err != nil {
			t.Fatal(err)
		}
		encoded, err := json.Marshal(s)
		if err != nil {
			t.Fatal(err)
		}
		var fields map[string]json.RawMessage
		_ = json.Unmarshal(encoded, &fields)
		if string(fields["cpu_bandwidth"]) != raw {
			t.Fatal("CPU bandwidth missing/changed", string(encoded))
		}
	}
}

func TestComposeSettingsBandwidthRejectsUnregisteredSpecAndKeepsLegacyMissing(t *testing.T) {
	for _, key := range []string{"cpus", "cpu_quota", "cpu_period"} {
		w, a := settingsFixture(t)
		raw, _ := json.Marshal(w)
		var spec map[string]json.RawMessage
		_ = json.Unmarshal(raw, &spec)
		spec[key] = json.RawMessage(`0`)
		raw, _ = json.Marshal(spec)
		_ = json.Unmarshal(raw, &w)
		if _, err := verifyComposeSettings("arr-run-0123456789ab", w, a); !errors.Is(err, ErrComposeOwnership) {
			t.Fatal("unregistered CPU request accepted", key, err)
		}
	}
	var legacy ComposeSettingsSnapshot
	if err := json.Unmarshal([]byte(`{"service":"router","cpu_set":"0-1"}`), &legacy); err != nil || legacy.CPUBandwidth != nil {
		t.Fatal("legacy absence was replaced", legacy, err)
	}
	raw, _ := json.Marshal(legacy)
	if strings.Contains(string(raw), "cpu_bandwidth") {
		t.Fatal("invented bandwidth in legacy snapshot", string(raw))
	}
}
