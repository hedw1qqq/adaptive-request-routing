# ADR0022 — serial batch, whole-block repeats и budget preflight

12.10.2026, T14. Scoped senior-architect plan; protocol2/API1/формулы неизменны. Статус: проектирование и последовательная реализация. Предыдущий milestone CLI3f8d249/CI38271315160 all3success.

## Canonical schedule

PreparedBatch строится только из BuildPlan + NewJobResolver. Выбор явный по CellKey/Block; выбирается весь contiguous paired group со всеми методами, включая no_age. Фильтрация отдельных алгоритмов запрещена. Порядок блоков и Position берутся из canonical plan независимо от порядка selection. Сохраняются PlanBinding, templates hashes, job identities, phases/order/E09 provenance; caller mutations не меняют cached schedule. Resolve для runtime меняет только новый run_id, возвращает полный JobResolution.

Functional fixture schedule имеет отдельный kind и явные короткие resolutions; не выдаётся за canonical matrix. Canonical durations не сокращаются для smoke. Registered plan не означает разрешения main study. Ни functional completed, ни budget proof не scientific validity.

## Runtime и persistent ledger

Serial executor вызывает owned RunCompose/готовый CLI adapter; один run в момент времени. До первого dispatch создаётся exclusive batch directory, сохраняется frozen schedule/hash и durable assignment (block/attempt/job/new run_id/project/output). Каждая попытка имеет новый каталог и каждый run — новый ID, при repeat сохраняются те же seeds/order/config кроме identity. Raw предыдущей попытки не меняются. Pending/not-attempted/error/cleanup evidence сохраняются, включая parent interruption.

После run отдельный verifier/T15 сообщает observed, external_invalid либо fatal с reason/evidence. Functional observed означает только проверенное завершение; нет scientific valid label. Workload errors, высокий p99, SLO violations и policy-dependent drops не являются основанием repeat. Unknown error не автоматически external. IO/ledger failure, parent cancel, unknown cleanup — fatal и прекращают dispatch. T15 classifier должен следовать frozen exclusion rules; пока он не реализован, runtime не объявляет main eligibility.

Внешний invalid повторяет весь paired block с начала, тем же порядком, максимум две попытки. Частичные успешные методы первой попытки не становятся отдельными независимыми blocks. Две invalid attempts того же block прекращают зависимый batch. Нет повторов HTTP/control commands, recreate или hidden retry внутри run. Cooldown прерываемый и входит в budget.

## Время и storage

BatchLimits задают per-run timeout<=15min, cleanup timeout<=5min на каждую collection/deletion stage, final payload cap и общий wall/storage ceiling. Preflight учитывает две попытки всех jobs, run timeout+две teardown stages+producer Close30s+canonical cooldown. Run timeout должен покрывать load extent+drain, оставшийся startup headroom явно не считать измеренным. Total storage включает per-run final payload cap и отдельный bounded batch schedule/ledger/receipt reserve. Arithmetic bounded; отказ до directory/dispatch. Staging quota/source/runtime/precision остаются T15 prerequisites, не скрываются этой оценкой.

Receipt reserve отдельно исправляется: native16KiB, Compose16KiB+512×N; недостаточный budget rejected до IO. Worst128 hash-map проверяется synthetic serialization, без запуска128containers.

## Модули и checklist

1. run_artifacts/compose_receipt_budget tests: private dynamic reserve, native regressions.
2. batch_plan.go/tests: immutable canonical groups/resolution/budget, explicit selections и matched parameters.
3. batch.go/ledger/tests: serial runtime, durable assignments/new IDs, whole-block repeats, two-invalid guard, canceled cooldown/recording/storage failures.
4. cmd/experiment batch CLI и separate short fixture kind; actual два short owned runs, interruption/partial index, independent Python hashes/ledger audit.
5. T15 verifier integration, full boundary review/race/CI/status/Issue/Project. T14/AC08 не закрывать раньше всех критериев; multiday confirmatory budget требует автора отдельно.

Риски: loss registration при превращении JobResolution в executable LoadResolution → полный wrapper сохранять рядом; mix partial blocks → block-attempt ledger; отбор до успеха → external-only classification; cleanup budget consumed → отдельные contexts; общий бюджет забывает retries → conservative two-attempt envelope. Изменения исследовательских exclusions через новый ADR до зависимого кода.
