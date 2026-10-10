# ADR 0006 — runner plan before execution

10.10.2026. Принято для T14. Первый bounded шаг — отдельный pure Go planner и CLI `experiment plan`, до lifecycle/Compose. Это расчёт protocol2, не разрешение на main series и не claim готовности runtime.

## Контракты и порядок

Planner строит уникальные workload cells S1–S7 из scenarios.md: profile/scenario/E09 alpha/method/block. Reused comparators не создают новых jobs. Block IDs2001–2020, seeds по configurations. Plan key не run_id: каждый execution/retry получает новый run_id в последующем runner. n допускается только10/20; phase budgets default90/5/30s, измерительная duration из сценария.

Paired jobs группируются по cell+block, включая ablations с defaults. Для каждого cell и stratum одинакового method set применяется один seeded shuffle и cyclic rotations по blocks; это даёт сбалансированные позиции (counts differ≤1 внутри stratum). Stable sorted cell/method names и FNV1a cell/stratum namespace фиксируют reproducible order; routing seed не используется planner. После назначения positions отдельный PCG shuffle перемешивает целые paired groups. CLI global schedule seed default300000, отдельно от block seeds b+300000; оба сохранены. Не запускать variants отдельным хвостом. Plan сохраняет order seed каждого block и алгоритм порядка.

Output содержит counts по series, ordered jobs, measurement/default phase seconds, E10 отдельно (180 micro samples,60 fast runs/1800measurement seconds) и reproduction отдельно36runs. Startup/pilot/calibration/invalid repeats/storage и E10-specific phase budget unknown, не0. CLI не вызывает Docker/HTTP/k6 и не обещает C_ref/VU/precision prerequisites.

## Scoped plan продолжения T14

Модули: internal/experiment planner → strict resolved config/load plan → subprocess/Compose lifecycle → timeline/ingestion/collection. cmd/experiment dispatches typed validate/plan/run/collect, без shell interpolation. Runtime ресурсов владеет только текущий unique Compose project; cleanup подтверждает project ID до удаления. Артефакты создаются эксклюзивно; raw запечатывает T15 после reconciliation. Health и HTTP contracts остаются v1, routing не меняется.

Риски и validation: ошибочный Cartesian product→independent literal counts/duration tests; split paired methods→group coverage/position tests; randomness drift→repeat deterministic test; readiness/timeline skew→measured send/ack barriers; unsafe cleanup→owned-project tests; partial ingestion→bounded counters+nonzero invalid runs. First checklist: failing planner tests, pure implementation+CLI, n10/n20 arithmetic and hosted CI; затем config/schema/runtime, реальный Grafana gate и interruption checks. Пока выполнен только первый этап, T14 Issue остаётся открыт.
