# T14 — первый шаг: pure planner

10.10.2026. T14 ещё не выполнена: реализован только расчёт и порядок серий по [ADR0006](../adr/0006-runner-planning.md). CLI plan не запускает Docker/k6/HTTP и не выдаёт разрешение на main runs.

## Доказательства

Первоначальные tests FAIL на отсутствующих BuildPlan и CLI run; после реализации проверены literal counts каждой series и сумма:

| Primary n | Уникальных workload jobs | Measurement s | 90+5+30s phases | Сумма s / h |
|---|---:|---:|---:|---:|
|10|468|149700|58500|208200 / 57.833333…|
|20|738|233700|92250|325950 / 90.541666…|

Отдельно E10:180micro samples,60fast runs/1800measurement seconds. Reproduction:36runs/11520measurement seconds. Неизвестные startup/pilot/calibration/invalid repeats/storage/extra phases перечислены, не подставлены0. CLI n10/n20 JSON независимо перепроверен Python суммированием jobs и counts по series.

Tests доказывают unique plan keys, правильные block/seed IDs, отсутствие отделённой variant от default comparator, contiguous paired groups, balanced positions внутри одинакового method-set stratum, deterministic order и изменение только order при смене schedule seed. n5/n30, negative phases, unknown command/flags и лишние args отклоняются. Run/collect пока явно unavailable.

Windows полный go test/vet/build; WSL Linux полный race suite прошёл. Commitc78d30c, hosted CI38053119559 success (Go и schemas+k6). Это расчётный бюджет, не замер скорости и не experimental dataset. Plan keys не заменяют fresh run_id при повторениях.

## Незавершённые требования T14

Strict YAML resolution и load stages, Compose images/digests/resource isolation, readiness/barrier/clock alignment, measured fault send/ack, original k6 log ingestion/losses, admin/process-down operations, drain/owned cleanup/interruption, stop after two invalid attempts, actual Grafana provisioning/rendering. Следующая реализация должна сохранять эти ограничения; Issue T14 остаётся In Progress.
