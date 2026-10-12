# T14 — owned Compose single-run API

12.10.2026. [ADR0021](../adr/0021-owned-compose-execution.md), [план](../architecture/compose-execution-plan.md). RunCompose выполняет один functional run: сохранение exact config/spec → fresh owned create → HostConfig requests → app/relay readiness → strict startup projection/hash/runtime GOMAXPROCS → boot → initial ACK → owned producer/private clock → timeline → joins → stop/collect → verified cleanup → hashes/receipt. Общий CLI и batch/repeats ещё не реализованы; T14/AC08 остаются открыты.

## Проверенные реальные запуски

Windows host, Docker desktop-linux; app image `sha256:f8bbacfa59b963e29b0e72e52fd1cac4757b1fa02a70b7f97a41ab980c766a0a`. Это локальная сборка из рабочего дерева предыдущего milestone, **source_verified=false**. Совместное CPU=0 — функциональная fixture, не измерительный placement. Реплик четыре; non-default config, workload seed=maxuint64, no queue, 17 ms deterministic delay. Короткие интервалы не заменяют протокол основной серии.

| Каталог (gitignored) | Go live fixture | Независимый Python audit |
|---|---|---|
| tmp/compose-run-startup-20261012 | PASS, 150.50 s, 390 client events | 37 payload hashes, initial startup diagnostics, contracts, accounting, daemon absence |
| tmp/compose-run-faults-20261012 | PASS, 164.85 s, 900 events | 37 hashes; state/degrade/recover/stop/start applied; replica-4 имеет два boot domains |
| tmp/compose-run-interrupt-20261012 | PASS, 149.89 s, отмена после producer binding и первых client events | 188 events, 36 hashes, aborted/parent_canceled; future commands не attempted; partial raw сохранены, containers/networks отсутствуют |
| tmp/compose-run-reviewed-faults-20261012 | PASS with race, 170.09 s, 900 events после трёх review fixes | 37 hashes, raw/timeline/boot domains и daemon absence проверены повторно |

Counts включают preconditioning/warmup; это не throughput основного окна. В fault fixture 20 s измерительной фазы, события 0/2/4/12 s. Контейнер сохраняет ID при restart; readiness подтверждается process adapter. Actual command bounds сохраняются; точность estimated phase origin не объявлена доказанной. Для каждого raw replica stream применяется audit_replica_stream; незакрытый boot не получает выдуманного tail count. Receipt physical_complete остаётся false независимо от результата локального stream audit.

Запуск свежей fixture: задать ARR_COMPOSE_RUN_FIXTURE_DIR (новый абсолютный каталог), ARR_COMPOSE_APP_IMAGE (обычный inspected image ID), optional ARR_COMPOSE_RUN_MODE=faults/interrupt, затем `go test ./internal/experiment -run RunComposeLive -count=1 -v`. На Windows обязательно сохранить exit code до удаления env. Каталоги уже выполненных запусков не перезаписывать.

Независимая проверка: `python -m tests.compose_run_check --input <каталог> --mode normal|faults|interrupt --verify-daemon`. Проверяются receipt schema, hashes, конфигурация input, ownership/settings, startup hash/GOMAXPROCS/resources, logical/client IDs, timeline, boot streams и отсутствие project resources на прежнем daemon. Partial interrupt допускает неполное logical/client множество, не маскируя его как научно valid run.

## Негативные проверки и ограничения

Hosted CI38265050069/2dd8d29: Go+schemas success, full Compose stage failure в первом run за9.03s. Исходный error только ErrComposeOwnership, retained hosted raw недоступны; root cause unknown. Linux race run на local Docker Desktop (`tmp/compose-run-linux-ci-repro-20261012`) прошёл73.91s/390events. Это не повтор hosted environment и не основание назвать CI failure transient. Stage-wrapped typed errors и bounded private job diagnostics добавлены для следующего exact commit. Научные flags false, T14 остаётся IP.

Strict startup parser: absent/repeated line, duplicate JSON keys, wrong run, extra top-level/nested fields отклоняются. Бounded Docker logs read; required trace/health files после readiness не могут молча отсутствовать. Invalid options отклоняются до artifact directory. Parent cancellation joins forwarder/producer/controller; independent cleanup context нужен даже при отменённом parent. Artifact payload budget ограничивает сохранённые файлы; writable staging ещё не имеет независимой filesystem quota — T15 storage prerequisite остаётся открытым.

Локально Go all/race, vet/build, Python 27 tests проходят. CI расширен тремя реальными modes и raw audit; hosted результат проверяется отдельно для точного pushed commit. После первого usage-limited вызова fresh reviewer выполнил ревью и нашёл три P2. Исправления: separate bounded contexts для collection и deletion, bound StartedUTC для owner starts и динамически принятых OwnedDocker.Start generations, сохранение typed writer IO error независимо от exec result. Негативные tests RED→GREEN: collector deadline не отменяет cleanup context; external restart отклоняется до удаления; planned adopted generation принимается; budget writer error остаётся ErrRunArtifacts после CLI cancellation. Повторный actual race fault run проверяется отдельно; исходное ревью не объявляется clean задним числом.

Все scientific/precision/source/resource/measurement-completion flags=false. Execution completed означает завершение owned lifecycle, а не seal, freeze, полноту научного окна или готовность H1/H2. Следующий scope: CLI/serial jobs/repeats/invalid guard и T15 provenance/runtime resources/completeness; затем calibration/pilot по gates.

CleanupTimeout ограничивает каждую из двух последовательных teardown стадий отдельно: collector и fresh deletion context, итого до 2×CleanupTimeout сверх отменённого parent. Не считать общий timeout одной стадией. External generation mismatch не разрешает mutation/cleanup чужого поколения: run invalid, CleanupVerified=false, требуется диагностика retained identity ledger; global prune/down запрещены. Дополнительный bindProcesses regression отклоняет внешний restart между initial Start и созданием process adapter; adoption не может задним числом принять новое initial поколение. Этот guard прошёл focused race tests; полный generated-run CI проверяет текущий код после commit.
