//go:build arrclock_spike

package main

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"runtime"
	"time"

	"go.k6.io/k6/v2/js/modules"
	"go.k6.io/k6/v2/lib"
)

const arrMaxSafeNS int64 = 1<<53 - 1

type arrClockRoot struct {
	origin time.Time
	epoch  string
}

type arrClockInstance struct {
	root *arrClockRoot
	vu   modules.VU
}

func init() {
	var token [16]byte
	if _, err := rand.Read(token[:]); err != nil {
		panic(err)
	}
	modules.Register("k6/x/arrclock_spike", &arrClockRoot{
		origin: time.Now(), epoch: hex.EncodeToString(token[:]),
	})
}

func (r *arrClockRoot) NewModuleInstance(vu modules.VU) modules.Instance {
	return &arrClockInstance{root: r, vu: vu}
}

func arrHasMonotonic(t time.Time) bool { return t != t.Round(0) }

func arrOffset(origin, sample time.Time) (int64, error) {
	if !arrHasMonotonic(origin) || !arrHasMonotonic(sample) {
		return 0, errors.New("spike: missing monotonic component")
	}
	ns := sample.Sub(origin).Nanoseconds()
	if ns < 0 || ns > arrMaxSafeNS {
		return 0, errors.New("spike: unsafe monotonic ns offset")
	}
	return ns, nil
}

func (i *arrClockInstance) nowNS() (int64, error) {
	return arrOffset(i.root.origin, time.Now())
}

func (i *arrClockInstance) scenarioOriginNS() (int64, error) {
	scenario := lib.GetScenarioState(i.vu.Context())
	if scenario == nil {
		return 0, errors.New("spike: no scenario state")
	}
	return arrOffset(i.root.origin, scenario.StartTime)
}

func (i *arrClockInstance) metadata() map[string]any {
	scenario := lib.GetScenarioState(i.vu.Context())
	return map[string]any{
		"kind": "arrclock_feasibility_custom", "research_results": false,
		"accuracy_verified": false, "go_version": runtime.Version(),
		"epoch_id": i.root.epoch, "epoch_has_monotonic": arrHasMonotonic(i.root.origin),
		"scenario_present":       scenario != nil,
		"scenario_has_monotonic": scenario != nil && arrHasMonotonic(scenario.StartTime),
	}
}

func (i *arrClockInstance) Exports() modules.Exports {
	return modules.Exports{Named: map[string]any{
		"nowNS": i.nowNS, "scenarioOriginNS": i.scenarioOriginNS, "metadata": i.metadata,
	}}
}
