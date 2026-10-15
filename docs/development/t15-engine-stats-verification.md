# T15 — owned Docker Engine stats: transport contract

15.10.2026. Реализован первый пункт [ADR0031](../adr/0031-owned-engine-stats.md): read-only client, bounded decoder, live fixture и независимая сверка raw/projection/ownership. Это подготовка периодического сбора ресурсов generator/auxiliary, который ещё требуется подключить к RunCompose; T15 остаётся In Progress.

## Проверенное поведение

Клиент использует закреплённые context/daemon и локальный Unix socket либо Windows named pipe через go-winio v0.6.4. API выбирается в пределах actual min/max и зарегистрированного диапазона1.44–1.51. Только `/version`, versioned `/info` для ID и exact registered stats paths. Redirect/proxy/retry запрещены. Один stats-запрос, bounded timeout/body; до и после него проверяются daemon, full container ID, image, role, run и expected generation. Ошибки сохраняют bounded raw, но не создают measurement.

CPU/throttling ns переводятся в секунды; memory usage/limit остаются байтами cgroup. Memory usage включает cache и не называется process RSS. Missing counters сохраняются null+reason. Engine API body допускает отсутствие optional id: значение response_id остаётся null+field_unavailable, identity проверяется по зарегистрированному пути и ownership snapshots. Это наблюдение не повышает global runtime/resource/science flags.

## Actual fixture

`tmp/t15-engine-stats-v2-20261015`: TestComposeOwnerLive PASS125.65s. Созданы9owned services/3networks,8services запущены, generator намеренно остаётся fresh/created. Два прохода по generator/clock-relay/prometheus/grafana дают8JSONL records:6running observations и2explicit not_running без stats query. Payload SHA256 `59f257fd1955be05154f80f2112d231efb3fd87ee56ee80941821741540e8ced`.

Independent `tests.compose_owner_check --verify-daemon` проверил hash, порядок/число records, raw-проекцию, target IDs из creation ledger, image IDs из settings snapshots, run/context/daemon/role, generation и неубывание cumulative counters между двумя observations. Verified removal ledger и actual daemon queries подтвердили cleanup. Running rows имеют неизвестный optional response_id; raw не исправлялся. Scientific results отсутствуют. Worktree-built fixture не выдаётся за committed full-source-chain proof.

Предыдущие `tmp/t15-engine-stats-20261015` и `tmp/t15-engine-stats-diagnostic-20261015` завершились FAIL из-за предположения об обязательном body id; diagnostic raw показал HTTP200 с отсутствующим optional id на Docker28.3.2/API1.51. Исправлен contract decoder, failed runs не backfilled; cleanup отдельно проверен. Первый failed run не сохранял raw failure, live fixture теперь пишет engine-stats-failed.json перед Fatal.

## Проверки

Windows full Go tests/vet/build и Linux full race/external consumer PASS. Python139tests PASS. Негативные проверки покрывают foreign identity/generation, bool/negative/fractional/overflow counters, duplicate/malformed/oversized JSON, unsupported API, redirects/status/cancellation, remote/traversal endpoints. Python дополнительно отвергает guessed response_id, чужой ledger ID и регресс cumulative CPU даже при пересчитанном SHA и согласованной raw-проекции. Fresh read-only boundary review transport/decoder/live contract: P1/P2 не обнаружены. Diff/format changed Go files PASS.

CI предыдущего environment milestone5f80daff/38639792801 terminal SUCCESS; CI текущего commit проверяется после push отдельно. Private ignored raw каталоги не публикуются в Git.

## Следующая обязательная работа

ADR0031 step2: serial supplementary loop generator/clock-relay/prometheus/grafana с immutable targets, atomic generator busy/generation publication, fixed cadence/skips, cancellation/join и fatal recorder propagation. Затем paired counter/coverage audit и actual normal/fault/interrupt. Полная приёмка T15 также требует full runtime/resource verifier, canonical manifest, native/batch integration и per-attempt index. Наличие работающего stats client не заменяет эти пункты.

Повторная offline проверка: `python -m tests.compose_owner_check --input <fixture-directory> --verify-daemon`. Live fixture запускается через TestComposeOwnerLive с новым ARR_COMPOSE_OWNER_FIXTURE_DIR и pinned ARR_COMPOSE_APP_IMAGE; использованный каталог не переиспользовать.
