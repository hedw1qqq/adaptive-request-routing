# T14 — первый шаг: pure planner

## Дополнение по ревью 10.10.2026

По ADR0007 добавлены configurable E09 rates, explicit preliminary budget и проверка registered parameters. Failing test сначала обнаружил отсутствующие API, отдельный CLI test — unknown e09-rates flag; после реализации оба проходят. Literal3×15 E09 jobs на synthetic [.65,.85,1.05] доказывают замену сетки без изменения468 jobs. Нулевые фазы допускает только предварительный budget; registered parameters требуют warmup90/180, drain5, cooldown30 и точного совпадения n/seed/rates.

VerifiedRegistration создаёт только strict loader. Проверены missing/unknown/duplicate/null fields, nested case aliases, invalid phases, отсутствующая provenance, несовпадающие source/raw hashes и rates, confirmatory block IDs в pilot source, path/drive/dot escape, oversized metadata; Linux проверяет также symlink escape. CLI registered из synthetic contract fixture сохраняет hash и запрещает все budget overrides. Научная eligibility источника, main authorization и precision_gate этим не подтверждены. Frozen rates/hash/provenance должны сохраняться и повторно проверяться будущими T15/T19.

Windows полный Go tests/vet/build и Linux race suite проходят; Python10 tests проверяет22 schemas. Native bound остаётся неизвестным. Историческийc78d30c ниже — исходный planner milestone, а runtime requirements T14 остаются открытыми.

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

Strict YAML resolution и load stages, scientific resource isolation/readiness/barrier/clock alignment, measured fault send/ack, protocol k6 ingestion/losses, admin/process-down operations, drain/interruption/repeats, stop after two invalid attempts. Functional Compose images/digests/raw/drain/owned cleanup и Grafana provisioning/rendering выполнены позже: [evidence](t14-compose-verification.md). Issue T14 остаётся In Progress до полного scientific runtime acceptance.
