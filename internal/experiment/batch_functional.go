package experiment

import (
	"context"
	"encoding/json"
)

// FunctionalBatch is an explicit short lifecycle fixture, never a shortened
// canonical study. It reuses the same serial executor, limits and owned adapter.
type FunctionalBatch struct{ schedule BatchSchedule }

func NewFunctionalBatch(blocks [][]LoadResolution, cooldownSeconds int, limits BatchLimits) (*FunctionalBatch, error) {
	if len(blocks) == 0 || len(blocks) > 16 || cooldownSeconds < 0 || cooldownSeconds > 60 || !validBatchLimits(limits) {
		return nil, ErrBatchPlan
	}
	b := &FunctionalBatch{schedule: BatchSchedule{SchemaVersion: 1, ProtocolVersion: 2, Kind: "functional_fixture_batch_schedule", Limits: limits, MaxBlockAttempts: batchMaxAttempts, Plan: PlanBinding{CooldownSeconds: cooldownSeconds}, Blocks: []BatchBlock{}, TemplateSHA256: map[string]string{}}}
	for bi, runs := range blocks {
		if len(runs) == 0 || len(runs) > 32 || b.schedule.Runs+len(runs) > 32 {
			return nil, ErrBatchPlan
		}
		block := BatchBlock{Selection: BatchSelection{CellKey: "functional_fixture", Block: bi + 1}, Jobs: []Job{}, FunctionalRuns: []LoadResolution{}}
		for _, run := range runs {
			r, err := validateComposeResolution(run)
			if err != nil {
				return nil, err
			}
			if r.MeasurementStartOffsetMS > 30000 || r.MeasurementEndOffsetMS-r.MeasurementStartOffsetMS > 60000 || r.MeasurementEndOffsetMS+r.LoadPlan.GracefulStopMS > limits.RunTimeoutMS {
				return nil, ErrBatchPlan
			}
			block.FunctionalRuns = append(block.FunctionalRuns, r)
		}
		b.schedule.Runs += len(runs)
		b.schedule.Blocks = append(b.schedule.Blocks, block)
	}
	if err := completeBatchBudget(&b.schedule); err != nil {
		return nil, err
	}
	// Snapshot all nested config slices/maps before retaining caller inputs.
	raw, err := json.Marshal(b.schedule)
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(raw, &b.schedule); err != nil {
		return nil, err
	}
	return b, nil
}

func (b *FunctionalBatch) Schedule() BatchSchedule {
	if b == nil {
		return BatchSchedule{}
	}
	raw, _ := json.Marshal(b.schedule)
	var result BatchSchedule
	_ = json.Unmarshal(raw, &result)
	return result
}

func (b *FunctionalBatch) resolveBatchLoad(bi, ji int, runID string) (LoadResolution, *JobResolution, error) {
	if b == nil || bi < 0 || bi >= len(b.schedule.Blocks) || ji < 0 || ji >= len(b.schedule.Blocks[bi].FunctionalRuns) {
		return LoadResolution{}, nil, ErrBatchPlan
	}
	r := b.Schedule().Blocks[bi].FunctionalRuns[ji]
	load, err := ResolveLoad(r.Config, ResolveOptions{RunID: runID, Endpoint: r.LoadPlan.Endpoint, WarmupSeconds: int(r.MeasurementStartOffsetMS / 1000), DrainSeconds: int(r.LoadPlan.GracefulStopMS / 1000)})
	return load, nil, err
}

func RunFunctionalBatch(parent context.Context, b *FunctionalBatch, o BatchRuntimeOptions) (BatchReceipt, error) {
	if b == nil {
		return BatchReceipt{}, ErrBatchExecution
	}
	return runBatch(parent, b, o)
}
