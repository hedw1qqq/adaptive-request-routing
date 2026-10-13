# T14 — serial runtime и Compose adapter

12.10.2026. Scope: ADR0022; protocol2/API1 и математическая семантика неизменны. Это функциональный orchestrator, не scientific verifier.

## Реализовано

`RunPreparedBatch` сохраняет frozen schedule и durable assignment до dispatch, исполняет jobs последовательно и сохраняет finished rows с SHA256 retained receipt. Каждый run имеет fresh независимые run_id/project и новый private directory. Сохранённый receipt проверяется по compose-execution schema, identity и равенству возвращённому value. Полный canonical JobResolution остаётся в assignment рядом с executable LoadResolution.

Default verdict — observed только для completed run с подтверждёнными cleanup/IO; optional Verify может сообщить evidence-backed external_invalid. Тогда повторяется весь block с начала, тем же порядком/config/seeds, максимум две попытки. После двух external-invalid attempts batch прекращается. Cancel, unknown cleanup, receipt mismatch и IO failure прекращают dispatch. Ошибки workload или плохие latency сами по себе не основания повторов. Отменяемый cooldown входит в preflight.

Assignment содержит отдельные run_timeout_ms, cleanup_timeout_ms и artifact_budget_bytes из immutable schedule. `ComposeBatchInvoke` передаёт их в owned RunCompose, не добавляет retries и возвращает после teardown. Deployment-wide options задают source/images/context/UID/auxiliary resources и admin/docker deadlines. Общий `ReserveComposePorts` используется adapter и одиночной CLI. Bind race не запускает повтор allocation/run.

Batch ledger reserve: 64KiB assignment и 8KiB result/summary на каждый possible run attempt, fixed64KiB и две копии schedule. Это retained artifact budget; writable staging quota пока не обеспечена.

## Проверки и границы доказательства

Synthetic control tests проверяют durable assignment до callback, explicit frozen limits, whole-block repeat с новыми identities, сохранение первого attempt, максимум две попытки, остановку при cancel/cleanup/error/foreign receipt. Это подставные serialized receipts, без Docker и научных наблюдений.

Замечание независимого ревью P2 воспроизведено: adapter IO error после корректного retained receipt раньше допускала external_invalid и повтор. Тест `TestBatchExecutorRejectsReceiptMismatchAndUnknownFailure/artifact_error` сначала упал (два dispatch/verifier вызова); после явной проверки `errors.Is(runErr, ErrRunArtifacts)` прошёл (один dispatch, ноль verifier вызовов).

Pure adapter tests проверяют projection identity/time/storage limits, независимость port slice, отказ malformed assignment до IO, canceled invocation без output и удержание всех выделенных портов. Focused Go/race для batch/adapter/receipt и cmd/experiment прошли. Общие `go test ./...`, `go test -race ./...`, `go vet ./...`, `go build ./...`, Python27 unittest и diff check прошли. Hosted CI нового runtime commit проверяется после push; успех предыдущего3dae2c9 не доказывает эту ревизию.

## Осталось до завершения T14

General T15 verifier, storage/source/runtime/completeness и frozen exclusion rules; текущая сверка receipt этого не доказывает. Все research/H1/H2 flags false. Ни batch preparation, ни completed execution не разрешают длительную main series. CLI и ledger IO checks добавлены отдельным следующим milestone ниже.

## Short owned batch milestone

13.10.2026: добавлен immutable `NewFunctionalBatch`/`RunFunctionalBatch`, отдельный functional_fixture_batch_schedule, максимум32runs/16blocks и короткие measurement/warmup. Private execution source переиспользует runtime и budget helper; канонические jobs/durations/seed/order не меняются. CanonicalJob у fixture null. Контрольный cancellation-in-cooldown test подтверждает один dispatch и отсутствие второго run.

Фактический normal race run в `tmp/compose-batch-normal-20261012` завершился за312.02s:390/389clients,37hashes на каждый run, fresh projects и verified cleanup. Interrupted fixture в `tmp/compose-batch-interrupt-20261012` сохранила completed389 и aborted118clients/36hashes; общий receipt aborted, runs_attempted2/blocks_observed0. После смены tool session финальный exit code interruption test недоступен; не выдаём его за сохранённый PASS. Retained raw/ledger/receipts обоих batches прошли независимый `python -m tests.batch_check ... --verify-daemon` (для второго также --interrupt), включая отсутствие owned containers/networks в daemon. Hosted новый fixture даст отдельное свидетельство Go process exit.

Auditor проверяет ровно один двух-run fixture: порядок assigned/finished, обязательный observed block summary для completed и его отсутствие для interrupted, полный scheduled set, config/load-plan связь с assignment, уникальные fresh identities, raw/receipt hashes, limits и cleanup. Это не general scientific verifier. Четыре негативных metadata-пробы сначала упали (missing summary/job, чужой retained config/plan принимались), после исправления проходят. Synthetic probes подменяют per-run checker только для изоляции batch metadata; реальные audits проверяют полный owned-run raw.

Независимый reviewer подтвердил P2 completeness и указал config linkage; затем review прерван usage limit. Исправления проверены RED→GREEN, остальные изменения просмотрены исполнителем; полностью завершённое fresh review этой второй границы не утверждается. Исходный runtime прошёл отдельное полное review с исправлением IO failure. Scientific/resource/source/precision gates по-прежнему false; Docker app image f8bbacfa… построен ранее из dirty tree, не clean HEAD proof.

13.10.2026: c5f31c3/CI38399353124 all3success, включая actual API normal/interruption и independent audit; hosted подтверждён Go process exit обеих fixtures. Старый локальный interruption exit остаётся недоступным, не заменяется задним числом. [CLI milestone и команды](batch-cli.md) проверены отдельно. `TestBatchLedgerWriteFailureStopsFurtherDispatch` закрывает реальный OS file descriptor после assignment и подтверждает один dispatch, отсутствие fabricated finished row, invalid receipt/IO=false. Private artifact factory доступна только внутренним tests, public BatchRuntimeOptions не позволяет заменить artifact owner.
