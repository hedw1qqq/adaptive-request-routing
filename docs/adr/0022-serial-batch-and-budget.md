# ADR0022 — serial batch, whole-block repeats и budget preflight

12.10.2026, T14. Scoped senior-architect plan; protocol2/API1/формулы неизменны. Статус: проектирование и последовательная реализация. Предыдущий milestone CLI3f8d249/CI38271315160 all3success.

## Canonical schedule

PreparedBatch строится только из BuildPlan + NewJobResolver. Выбор явный по CellKey/Block; выбирается весь contiguous paired group со всеми методами, включая no_age. Фильтрация отдельных алгоритмов запрещена. Порядок блоков и Position берутся из canonical plan независимо от порядка selection. Сохраняются PlanBinding, templates hashes, job identities, phases/order/E09 provenance; caller mutations не меняют cached schedule. Resolve для runtime меняет только новый run_id, возвращает полный JobResolution.

Functional fixture schedule имеет отдельный kind и явные короткие resolutions; не выдаётся за canonical matrix. Canonical durations не сокращаются для smoke. Registered plan не означает разрешения main study. Ни functional completed, ни budget proof не scientific validity.

`NewFunctionalBatch` принимает явные blocks LoadResolution, максимум32 runs/16 blocks, measurement<=60s и warmup<=30s; сохраняет immutable copies с kind functional_fixture_batch_schedule и пустыми canonical Jobs. Runtime использует private batchExecutionSource для PreparedBatch/FunctionalBatch и общий executor/budget helper. Canonical source сохраняет полный JobResolution; functional source возвращает null canonical_job. Short fixtures не получают registration или causal-study статус. Independent `tests.batch_check` предназначен только для конкретного двух-run lifecycle fixture, не заменяет general T15 verifier.

## Runtime и persistent ledger

Scoped runtime contracts: BatchAssignment содержит block/attempt/job indices, fresh run_id/project/directory, executable LoadResolution и nullable полный JobResolution. Invoke обязан завершить owned run/cleanup до возврата; receipt читается из назначенного directory, проверяется schema/identity и равенство возвращённому value. Verify отдельный callback, default только observed для completed+cleanup+IO; invalid/unknown fatal. Research flags всегда false. Ledger сохраняет assignment до Invoke и finished с receipt path/hash и verdict после join; полный SHA map не дублируется в каждой result row. Callback/IO failure останавливает dispatch; caller callbacks обязаны быть bounded. Для ledger резервировать64KiB assignment+8KiB result/summary на каждый possible run attempt, плюс fixed64KiB/schedule. Whole attempt summary и skipped rows входят в этот запас.

Serial executor вызывает owned RunCompose/готовый CLI adapter; один run в момент времени. До первого dispatch создаётся exclusive batch directory, сохраняется frozen schedule/hash и durable assignment (block/attempt/job/new run_id/project/output). Каждая попытка имеет новый каталог и каждый run — новый ID, при repeat сохраняются те же seeds/order/config кроме identity. Raw предыдущей попытки не меняются. Pending/not-attempted/error/cleanup evidence сохраняются, включая parent interruption.

После run отдельный verifier/T15 сообщает observed, external_invalid либо fatal с reason/evidence. Functional observed означает только проверенное завершение; нет scientific valid label. Workload errors, высокий p99, SLO violations и policy-dependent drops не являются основанием repeat. Unknown error не автоматически external. IO/ledger failure, parent cancel, unknown cleanup — fatal и прекращают dispatch. T15 classifier должен следовать frozen exclusion rules; пока он не реализован, runtime не объявляет main eligibility.

Внешний invalid повторяет весь paired block с начала, тем же порядком, максимум две попытки. Частичные успешные методы первой попытки не становятся отдельными независимыми blocks. Две invalid attempts того же block прекращают зависимый batch. Нет повторов HTTP/control commands, recreate или hidden retry внутри run. Cooldown прерываемый и входит в budget.

## Время и storage

Граница adapter: каждый durable BatchAssignment содержит BatchRunLimits (run_timeout_ms, cleanup_timeout_ms, artifact_budget_bytes), скопированные из frozen schedule. ComposeBatchInvoke получает только неизменные deployment inputs (source root, pinned images, daemon context, UID/GID, auxiliary resources, admin/docker deadlines); project/directory/run identity, lifetime и storage ceiling берутся исключительно из assignment. Общий ReserveComposePorts удерживает все loopback ports одновременно до validation, затем освобождает непосредственно перед RunCompose. Bind race — fatal без повторного выбора портов. Adapter возвращает только после owned teardown; отмена и ErrRunArtifacts не передаются exclusion classifier.

Проверки границы: assignment limits доступны до dispatch; pure projection сохраняет identities/limits и отвергает malformed limits/ports; serial executor tests проверяют IO/cancel без повторов. Actual short batch и interruption проверяются отдельно от synthetic fixtures. Storage ceiling относится к retained payload; staging quota остаётся явно открытой T15, не объявляется обеспеченной.

BatchLimits задают per-run timeout<=15min, cleanup timeout<=5min на каждую collection/deletion stage, final payload cap и общий wall/storage ceiling. Preflight учитывает две попытки всех jobs, run timeout+две teardown stages+producer Close30s+canonical cooldown. Run timeout должен покрывать load extent+drain, оставшийся startup headroom явно не считать измеренным. Total storage включает per-run final payload cap и отдельный bounded batch schedule/ledger/receipt reserve. Arithmetic bounded; отказ до directory/dispatch. Staging quota/source/runtime/precision остаются T15 prerequisites, не скрываются этой оценкой.

Receipt reserve отдельно исправляется: native16KiB, Compose16KiB+512×N; недостаточный budget rejected до IO. Worst128 hash-map проверяется synthetic serialization, без запуска128containers.

## Модули и checklist

CLI boundary (scoped plan,13.10.2026): `batch-plan` выводит JSON schedule без IO/deployment; `run-batch` пересобирает его из тех же inputs и требует exact equality с `--expected-schedule` до dispatch. Canonical inputs: --delay-config/--cpu-config, repeated --select CellKey:Block, существующие shared plan flags (registered сохраняет source/frozen parameters). Functional inputs: repeated --fixture-resolution; смешивание с canonical/plan flags запрещено, kind остаётся отдельным. --limits — strict bounded JSON BatchLimits. Run CLI принимает --purpose functional, explicit --batch-id/output/context/app-image/aux-cpus, overall --timeout<=2h и требует покрытия conservative worst_wall_ms; это локальный execution guard, не изменение protocol или разрешение multiday study. Static options/lock validation перед runtime; callbacks classifier в CLI пока отсутствуют, поэтому неизвестная ошибка останавливает серию. Изменённый template/limit/order/registration между plan/run не silently accepted. SIGINT/SIGTERM родитель передаёт existing executor/owned teardown. New output directory exclusive; stdout compact receipt и nonzero error при invalid/aborted.

Validation CLI: dry canonical whole-group count/order и fixture distinction, strict malformed/duplicate/unknown/oversize JSON, смешанные flags, ожидаемый schedule mismatch и слишком маленький/большой wall timeout до directory; actual compiled short batch и SIGINT с независимым retained raw/index audit. Source/precision/general T15 classifier остаются unverified. Не вводить CLI алгоритмические overrides.

1. run_artifacts/compose_receipt_budget tests: private dynamic reserve, native regressions.
2. batch_plan.go/tests: immutable canonical groups/resolution/budget, explicit selections и matched parameters.
3. batch.go/ledger/tests: serial runtime, durable assignments/new IDs, whole-block repeats, two-invalid guard, canceled cooldown/recording/storage failures.
4. cmd/experiment batch CLI и separate short fixture kind; actual два short owned runs, interruption/partial index, independent Python hashes/ledger audit.
5. T15 verifier integration, full boundary review/race/CI/status/Issue/Project. T14/AC08 не закрывать раньше всех критериев; multiday confirmatory budget требует автора отдельно.

Риски: loss registration при превращении JobResolution в executable LoadResolution → полный wrapper сохранять рядом; mix partial blocks → block-attempt ledger; отбор до успеха → external-only classification; cleanup budget consumed → отдельные contexts; общий бюджет забывает retries → conservative two-attempt envelope. Изменения исследовательских exclusions через новый ADR до зависимого кода.
