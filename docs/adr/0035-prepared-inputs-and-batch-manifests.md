# ADR 0035 — prepared inputs и batch → canonical manifest

18.10.2026. Scoped senior-architect plan T15. Public routing/HTTP API1 и protocol2 математика не меняются.

## Проблема и граница

PreparedBatch хранит private normalized templates, полный BuildPlan и verified registration, но raw batch сохраняет только hashes/selected jobs. Восстановление template из scenario config недопустимо. Canonical projector пока читает job identity только из standalone job-resolution; executable batch raw имеет LoadResolution, а wrapper находится в ledger. Cached index не служит trusted proof.

## Решение и data contracts

1. PreparedBatch snapshots bounded `batch-inputs.json`: schema1/protocol2/kind=protocol2_prepared_inputs, research_results=false; plan_json — точные bytes нормализованного Go Plan как JSON string; templates — profile→точный normalized template JSON string; registration nullable object с exact registration_json и nullable pilot_selection_json. Большие pilot raw не копируются: их hash references сохраняются в selection; недоступные prerequisites остаются unknown.
2. Plan и template hashes считаются по UTF-8 bytes сохранённых строк, без reserialization Python. Registration snapshot берётся во время LoadRegistration после проверки файлов; его hash совпадает с исходными bytes, не reconstructed DTO. Private fields immutable, наружу только копии. Snapshot≤8MiB.
3. Новые canonical schedules имеют optional inputs_sha256/inputs_bytes (оба вместе). SHA относится к полному batch-inputs.json с encoder newline. Functional fixture/legacy schedules без полей совместимы и не получают synthetic inputs. Metadata reserve включает2×input bytes до budget acceptance; execution пишет и Sync snapshot до schedule/первого assignment. Receipt hash map включает новый файл. In-memory snapshot inconsistency rejected до dispatch.
4. Python audit проверяет snapshot/header/hash/size/template hashes/config schema и registration/selection metadata agreement. Stored plan используется для существующей full ordered-group validation; optional separate plan должен согласоваться с capture. Capture/binding не доказывает независимую compiler reproduction или качество pilot raw: отдельные gates остаются unknown, main не разрешается.
5. `seal_batch_run(batch_root,run_id,destination,...)` заново выполняет batch audit и run verification, получает job только из согласованного schedule/ledger/retained resolution join. Cached index, произвольные block/series CLI overrides не принимаются. Source commit только через существующий source binder. Functional/legacy missing identity остаётся null; malformed/invalid inputs отражаются blockers.
6. Canonical projection может заполнить известные series/block из проверенного wrapper даже при остальных FAIL/UNKNOWN, но envelope остаётся unsealed. Batch/attempt/input/provenance gates добавляются независимо. Перед atomic publication повторно сверяются batch inventory и optional external plan SHA; нельзя публиковать metadata после изменения sibling run/ledger. Существующий no-replace publisher/checksums/retention переиспользуются.

## Модули и state

Go: registration.go private snapshot; batch_inputs.go/new tests; batch_plan.go immutable snapshot/hash/size/reserve; batch.go optional source writer. FunctionalBatch lifecycle не меняется. Python: batch_verification.py capture/binding + exact plan publication, canonical_manifest.py fresh batch context/projection/guard; contract/Go→Python fixtures и CI. Новый artifact schema, interfaces/acceptance/status/handoff актуализируются.

## Риски и validation

- Frozen identity hash vs reserialized float/map order: хранить exact strings и encoder bytes; проверить fractional values/Go→Python.
- TOCTOU registration: snapshot bytes в момент successful loader; последующие изменения исходного файла не меняют PreparedBatch, mismatch в supplied external evidence не скрывать.
- Budget regression/legacy: pure preparation, snapshot clone/mutation, слишком малый budget до artifacts, old fixture без capture, encoder SHA/size и partial write tests.
- Cached/foreign job injection: mixed run IDs/config/load/job/plan/template negatives; projection не берёт job из cached index.
- Changed batch during sealing: mutate sibling/ledger in seam, no destination/staging publication; source inventory immutable.
- Fresh review обнаружил late index publication P2: raw/plan менялись после раннего guard в verify_index(stage). RED→GREEN regressions raw и external-plan whitespace; финальные guards перенесены после verification/fsync, непосредственно перед no-replace publish. Это detection guard для завершённых неизменяемых raw, не блокировка concurrent writer; запуск audit во время записи не поддерживается.
- Positive contract fixture только synthetic, actual functional outputs остаются unsealed; отсутствие host/resource/precision facts не восполняется defaults.

## Implementation checklist

1. Tests snapshots/budget/registration exact bytes → Go capture.
2. Schema и Python capture/plan binding tests, Go→Python export.
3. Fresh batch canonical projection, negative context/publication tests.
4. Focused/full appropriate checks, actual offline legacy + synthetic captured artifacts, fresh boundary review.
5. Документы, main commit/push, Issue/Project и точный CI handle. T15 не закрывать до полной приёмки; compiler reproduction/registration raw prerequisites и T16+ остаются в общем goal.
