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

Отдельный short functional fixture schedule, actual serial owned runs и parent interruption, независимый Python ledger/hash audit, batch CLI. Нужны негативные проверки отказа durable записи и interruption в cooldown. T15 должен проверять payload hashes/config/runtime/source/completeness и frozen exclusion rules; текущая сверка receipt этого не доказывает. Все research/H1/H2 flags false. Ни batch preparation, ни completed execution не разрешают длительную main series.
