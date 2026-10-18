package experiment

import (
	"encoding/json"
	"errors"
	"fmt"
)

var ErrBatchPlan = errors.New("batch: invalid selection, configuration or budget")

const (
	batchMaxAttempts        = 2
	batchAssignmentMaxBytes = 64 << 10
	batchResultReserveBytes = 8 << 10
)

type BatchSelection struct {
	CellKey string `json:"cell_key"`
	Block   int    `json:"block"`
}
type BatchLimits struct {
	RunTimeoutMS        int64 `json:"run_timeout_ms"`
	CleanupTimeoutMS    int64 `json:"cleanup_timeout_ms"`
	PerRunArtifactBytes int64 `json:"per_run_artifact_bytes"`
	WallBudgetMS        int64 `json:"wall_budget_ms"`
	ArtifactBudgetBytes int64 `json:"artifact_budget_bytes"`
}
type BatchBlock struct {
	Selection      BatchSelection   `json:"selection"`
	Jobs           []Job            `json:"jobs"`
	FunctionalRuns []LoadResolution `json:"functional_runs,omitempty"`
}
type BatchSchedule struct {
	SchemaVersion        int               `json:"schema_version"`
	ProtocolVersion      int               `json:"protocol_version"`
	Kind                 string            `json:"kind"`
	ExecutionAuthorized  bool              `json:"execution_authorized"`
	ResearchResults      bool              `json:"research_results"`
	Plan                 PlanBinding       `json:"plan"`
	Blocks               []BatchBlock      `json:"blocks"`
	TemplateSHA256       map[string]string `json:"template_sha256"`
	InputsSHA256         string            `json:"inputs_sha256,omitempty"`
	InputsBytes          int64             `json:"inputs_bytes,omitempty"`
	Limits               BatchLimits       `json:"limits"`
	MaxBlockAttempts     int               `json:"max_block_attempts"`
	Runs                 int               `json:"runs"`
	WorstRunAttempts     int               `json:"worst_run_attempts"`
	WorstWallMS          int64             `json:"worst_wall_ms"`
	WorstArtifactBytes   int64             `json:"worst_artifact_bytes"`
	MetadataReserveBytes int64             `json:"metadata_reserve_bytes"`
}

// PreparedBatch owns a frozen canonical selection. Preparation alone grants no
// execution or scientific eligibility; runtime must apply its separate gates.
type PreparedBatch struct {
	schedule  BatchSchedule
	resolvers map[string]*JobResolver
	inputs    []byte
}

func validBatchLimits(limits BatchLimits) bool {
	return limits.RunTimeoutMS > 0 && limits.RunTimeoutMS <= 900000 && limits.CleanupTimeoutMS > 0 && limits.CleanupTimeoutMS <= 300000 && limits.PerRunArtifactBytes >= 64<<10 && limits.PerRunArtifactBytes <= 1<<40 && limits.WallBudgetMS > 0 && limits.WallBudgetMS <= 90*24*60*60*1000 && limits.ArtifactBudgetBytes >= 64<<10 && limits.ArtifactBudgetBytes <= 1<<40
}

func NewPreparedBatch(options PlanOptions, templates map[string]Config, selected []BatchSelection, limits BatchLimits) (*PreparedBatch, error) {
	if len(selected) == 0 || len(selected) > 1024 || !validBatchLimits(limits) {
		return nil, ErrBatchPlan
	}
	plan, err := BuildPlan(options)
	if err != nil {
		return nil, errors.Join(ErrBatchPlan, err)
	}
	wanted := map[BatchSelection]bool{}
	for _, selection := range selected {
		if wanted[selection] {
			return nil, ErrBatchPlan
		}
		wanted[selection] = true
	}
	b := &PreparedBatch{resolvers: map[string]*JobResolver{}, schedule: BatchSchedule{SchemaVersion: 1, ProtocolVersion: 2, Kind: "protocol2_batch_schedule", Blocks: []BatchBlock{}, TemplateSHA256: map[string]string{}, Limits: limits, MaxBlockAttempts: batchMaxAttempts}}
	// BuildPlan emits contiguous complete groups in the registered paired order.
	for i := 0; i < len(plan.Jobs); {
		first := plan.Jobs[i]
		selection := BatchSelection{first.CellKey, first.Block}
		end := i + 1
		for end < len(plan.Jobs) && plan.Jobs[end].CellKey == first.CellKey && plan.Jobs[end].Block == first.Block {
			end++
		}
		if wanted[selection] {
			resolver := b.resolvers[first.Profile]
			if resolver == nil {
				template, exists := templates[first.Profile]
				if !exists {
					return nil, fmt.Errorf("%w: profile template %s required", ErrBatchPlan, first.Profile)
				}
				resolver, err = NewJobResolver(options, template)
				if err != nil {
					return nil, errors.Join(ErrBatchPlan, err)
				}
				b.resolvers[first.Profile] = resolver
				b.schedule.TemplateSHA256[first.Profile] = resolver.templateHash
				b.schedule.Plan = resolver.plan
			}
			block := BatchBlock{Selection: selection, Jobs: make([]Job, end-i)}
			for pos, job := range plan.Jobs[i:end] {
				if job.Position != pos {
					return nil, ErrBatchPlan
				}
				resolved, err := resolver.Resolve(job.PlanKey, LoadIdentity{RunID: "batch_preflight", Endpoint: "http://router:8080/v1/work"})
				if err != nil {
					return nil, errors.Join(ErrBatchPlan, err)
				}
				if resolved.MeasurementEndOffsetMS+resolved.LoadPlan.GracefulStopMS > limits.RunTimeoutMS {
					return nil, fmt.Errorf("%w: run timeout cannot cover %s load+drain", ErrBatchPlan, job.PlanKey)
				}
				block.Jobs[pos] = cloneJob(job)
			}
			b.schedule.Blocks = append(b.schedule.Blocks, block)
			b.schedule.Runs += len(block.Jobs)
			delete(wanted, selection)
		}
		i = end
	}
	if len(wanted) != 0 || len(b.schedule.Blocks) == 0 {
		return nil, ErrBatchPlan
	}
	b.inputs, err = prepareBatchInputs(plan, b.resolvers, options.Registration)
	if err != nil {
		return nil, errors.Join(ErrBatchPlan, err)
	}
	b.schedule.InputsSHA256, b.schedule.InputsBytes, err = preparedInputsDescriptor(b.inputs)
	if err != nil {
		return nil, errors.Join(ErrBatchPlan, err)
	}
	if err := completeBatchBudget(&b.schedule); err != nil {
		return nil, err
	}
	return b, nil
}

func completeBatchBudget(schedule *BatchSchedule) error {
	limits := schedule.Limits
	schedule.WorstRunAttempts = schedule.Runs * batchMaxAttempts
	perRun := limits.RunTimeoutMS + 2*limits.CleanupTimeoutMS + 30000 + int64(schedule.Plan.CooldownSeconds)*1000
	schedule.WorstWallMS = int64(schedule.WorstRunAttempts) * perRun
	// Two copies of the schedule plus bounded assignment/result rows for
	// every possible run attempt, and fixed receipt/header space. Raw caps below
	// cover retained per-run payloads, not a filesystem quota for staging.
	raw, err := json.Marshal(schedule)
	if err != nil {
		return err
	}
	schedule.MetadataReserveBytes = 64<<10 + 2*int64(len(raw)) + 2*schedule.InputsBytes + int64(schedule.WorstRunAttempts)*(batchAssignmentMaxBytes+batchResultReserveBytes)
	schedule.WorstArtifactBytes = int64(schedule.WorstRunAttempts)*limits.PerRunArtifactBytes + schedule.MetadataReserveBytes
	if schedule.WorstWallMS > limits.WallBudgetMS || schedule.WorstArtifactBytes > limits.ArtifactBudgetBytes {
		return ErrBatchPlan
	}
	return nil
}

func (b *PreparedBatch) Schedule() BatchSchedule {
	if b == nil {
		return BatchSchedule{}
	}
	raw, _ := json.Marshal(b.schedule)
	var result BatchSchedule
	_ = json.Unmarshal(raw, &result)
	return result
}

func (b *PreparedBatch) Resolve(blockIndex, jobIndex int, runID string) (JobResolution, error) {
	if b == nil || blockIndex < 0 || blockIndex >= len(b.schedule.Blocks) || jobIndex < 0 || jobIndex >= len(b.schedule.Blocks[blockIndex].Jobs) {
		return JobResolution{}, ErrBatchPlan
	}
	job := b.schedule.Blocks[blockIndex].Jobs[jobIndex]
	return b.resolvers[job.Profile].Resolve(job.PlanKey, LoadIdentity{RunID: runID, Endpoint: "http://router:8080/v1/work"})
}

func (b *PreparedBatch) resolveBatchLoad(bi, ji int, runID string) (LoadResolution, *JobResolution, error) {
	job, err := b.Resolve(bi, ji, runID)
	if err != nil {
		return LoadResolution{}, nil, err
	}
	load, err := ResolveLoad(job.Config, ResolveOptions{RunID: runID, Endpoint: "http://router:8080/v1/work", WarmupSeconds: job.Plan.WarmupSeconds, DrainSeconds: job.Plan.DrainSeconds})
	return load, &job, err
}
