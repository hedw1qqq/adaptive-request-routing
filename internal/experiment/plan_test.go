package experiment

import (
	"reflect"
	"strconv"
	"testing"
)

func TestProtocolMatrixCountsAndBudget(t *testing.T) {
	for _, fixture := range []struct {
		n, count, measurement, budget int
		s1, s4a                       int
	}{{10, 468, 149700, 208200, 240, 30}, {20, 738, 233700, 325950, 480, 60}} {
		p, err := BuildPlan(PlanOptions{PrimaryBlocks: fixture.n, WarmupSeconds: 90, DrainSeconds: 5, CooldownSeconds: 30})
		if err != nil {
			t.Fatal(err)
		}
		if len(p.Jobs) != fixture.count || p.WorkloadRuns != fixture.count || p.MeasurementSeconds != fixture.measurement || p.WorkloadBudgetSeconds != fixture.budget {
			t.Fatalf("n%d: jobs=%d measurement=%d budget=%d", fixture.n, len(p.Jobs), p.MeasurementSeconds, p.WorkloadBudgetSeconds)
		}
		counts := map[string]int{"S1": fixture.s1, "S2": 60, "S3": 45, "S4a": fixture.s4a, "S4b": 10, "S4c": 10, "S5a": 18, "S5b": 10, "S6": 30, "S7": 15}
		if !reflect.DeepEqual(p.SeriesCounts, counts) {
			t.Fatal(p.SeriesCounts)
		}
		if p.E10.MicroSamples != 180 || p.E10.FastRuns != 60 || p.E10.FastMeasurementSeconds != 1800 || p.Reproduction.WorkloadRuns != 36 || p.Reproduction.MeasurementSeconds != 11520 {
			t.Fatal("extra budget changed", p.E10, p.Reproduction)
		}
		seen := map[string]bool{}
		for _, job := range p.Jobs {
			if seen[job.PlanKey] || job.Seeds.Workload != uint64(job.Block) || job.Seeds.Routing != uint64(job.Block+100000) || job.Seeds.Fault != uint64(job.Block+200000) || job.Seeds.Order != uint64(job.Block+300000) {
				t.Fatal("duplicate job/wrong seeds", job)
			}
			seen[job.PlanKey] = true
			if job.Block < 2001 || job.Block >= 2001+fixture.n {
				t.Fatal("wrong block", job)
			}
		}
	}
}

func TestPlanPairedCoverageAndBalancedOrder(t *testing.T) {
	p, err := BuildPlan(PlanOptions{PrimaryBlocks: 10})
	if err != nil {
		t.Fatal(err)
	}
	groups := map[string][]Job{}
	finishedGroups := map[string]bool{}
	lastGroup := ""
	positions := map[string]map[string]map[int]int{}
	for _, j := range p.Jobs {
		key := j.CellKey + "/" + strconv.Itoa(j.Block)
		if key != lastGroup {
			if finishedGroups[key] {
				t.Fatal("paired group split", key)
			}
			finishedGroups[key], lastGroup = true, key
		}
		groups[key] = append(groups[key], j)
		stratum := j.OrderStratum
		if positions[stratum] == nil {
			positions[stratum] = map[string]map[int]int{}
		}
		method := string(j.Algorithm) + "/" + string(j.Variant)
		if positions[stratum][method] == nil {
			positions[stratum][method] = map[int]int{}
		}
		positions[stratum][method][j.Position]++
	}
	for _, jobs := range groups {
		seen := map[string]bool{}
		for _, j := range jobs {
			seen[string(j.Algorithm)+"/"+string(j.Variant)] = true
		}
		for _, j := range jobs {
			if j.Variant != "default" && !seen[string(j.Algorithm)+"/default"] {
				t.Fatal("variant separated from comparator", jobs)
			}
		}
	}
	for _, methods := range positions {
		for _, byPosition := range methods {
			minCount, maxCount := len(p.Jobs), 0
			for i := range len(methods) {
				count := byPosition[i]
				minCount = min(minCount, count)
				maxCount = max(maxCount, count)
			}
			if maxCount-minCount > 1 {
				t.Fatal("unbalanced stratum", byPosition)
			}
		}
	}
	p2, err := BuildPlan(PlanOptions{PrimaryBlocks: 10})
	if err != nil || !reflect.DeepEqual(p, p2) {
		t.Fatal("plan nondeterministic", err)
	}
	p3, err := BuildPlan(PlanOptions{PrimaryBlocks: 10, OrderSeed: 1})
	if err != nil || reflect.DeepEqual(p.Jobs, p3.Jobs) || p3.WorkloadRuns != p.WorkloadRuns {
		t.Fatal("order seed must change order only", err)
	}
}

func TestPlanRejectsUnregisteredChoicesAndSeparatesPhases(t *testing.T) {
	for _, c := range []PlanOptions{{PrimaryBlocks: 5}, {PrimaryBlocks: 30}, {PrimaryBlocks: 10, WarmupSeconds: -1}} {
		if _, err := BuildPlan(c); err == nil {
			t.Fatal("unregistered plan accepted", c)
		}
	}
	p, err := BuildPlan(PlanOptions{PrimaryBlocks: 10, WarmupSeconds: 1, DrainSeconds: 2, CooldownSeconds: 3})
	if err != nil || p.WorkloadBudgetSeconds != 149700+468*6 {
		t.Fatal("phase arithmetic", err, p.WorkloadBudgetSeconds)
	}
	if len(p.ExcludedCosts) == 0 {
		t.Fatal("unknown costs hidden")
	}
}
