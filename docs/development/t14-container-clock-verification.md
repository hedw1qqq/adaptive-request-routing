# T14 — private container clock transport

12.10.2026. Реализованы ClockRelay, host RunClockForwarder и cmd/clock-relay по [ADR0019](../adr/0019-container-clock-relay.md). Это transport prerequisite, не полный Compose runner и не результат H1–H3.

Relay передаёт исходные bytes трёх ordered one-use setup probes в host ProducerClock и возвращает его ACK; timestamps не создаёт. Два listeners разделяют producer/control routes. Bearer token, strict JSON/UTF-8/identity/order,4KiB limit, один pending exchange/pull и bounded IO. Forwarder допускает только numeric loopback, отключает proxy/redirects и ограничивает empty pulls интервалом250ms. Close joins handlers; CLI joins servers по SIGINT/SIGTERM.

## Проверки и границы evidence

RED→GREEN: отсутствовавшие API/CLI/header export; invalid config/auth/path/method/type/case/missing/null/size/order, duplicate/unissued/mismatched/expired ACK, concurrent pulls, one-use offer, parent cancellation, Close joins и redirect/foreign origin. Отдельные negatives воспроизвели premature join при rejected response IO и busy polling при немедленном204. Invalid UTF-8 с replacement-character run получал504 и расходовал probe; после исправления400, ready=true. HTTP binding tests сверяют original ACK и owned ledger, без подмены часов. Независимое read-only review дополнительных P1/P2 не выявило.

Actual Docker fixture: pinned k6/runtime из infra/images.lock.json, Linux helper binary, fresh project/run/full IDs, read-only inputs, CPU1/memory512MiB/pids128, cap-drop/no-new-privileges; нет Docker socket/host network. Generator и relay соединены internal clock network; отдельный control bridge содержит только relay. Control port публикуется только на host127.0.0.1. Configured network проверяется до Start, attached membership — до Bind. Cleanup проверяет daemon/labels/image/generation, удаляет только собственные exited containers и пустые сети.

Internal-only helper не получил published host port; failed raw сохранён в tmp/docker-clock-20261011. Исправленная topology прошла в tmp/docker-clock-bridge-20261011; финальный повтор после UTF-8 fix — tmp/docker-clock-final-20261012. Complete:300 client records,1summary,3owned probes. Endpoint127.0.0.1:1 внутри generator намеренно недоступен: это transport/lifecycle fixture, не router benchmark. Wrong setup token:0clients/0summary/0probes, actual k6 nonzero exit, без anchor/binding. Генератор/helper exited и owned resources удалены после join. Actual producer cancellation проверена отдельно в [ADR0018 evidence](t14-docker-producer-verification.md); relay cancellation здесь проверяется HTTP/CLI tests, без заявления о полном interrupted Compose run.

Python audit независимо сверяет raw/records/schema/counts и container generations/networks, пересчитывает conditional interval из всех source/host samples. Diagnostic UTC не приравнивается к monotonic offsets. uncertainty=null, H1/H2 eligibility=false, все научные flags=false. Полный T15 seal, resource provenance и measurement completion этим не подтверждены.

Локальные проверки: Go test/vet/build, Linux all-Go race, Python26unit tests, Node и pinned k6 selftests169checks; actual fixture и Python audit. CI добавляет actual Dockerclock fixture под race и offline audit; hosted result привязывается к точному commit в Issue14.

Первый hosted CI38174902847: Go/schemas PASS, container stage остановился до создания ресурсов — pinned runtime отсутствовал в local image store. Предшествующий Dockerfile build не обеспечил standalone runtime для fixture. Workflow явно pull digest из validated lock перед test; сам live test не выполняет скрытый pull. Проверки lifecycle/clock не ослаблены. Повторный hosted result записывается отдельно по исправленному commit.

## Воспроизведение

Из checkout с local Docker daemon, Python dependencies и предварительно pulled pinned image references:

```text
CGO_ENABLED=0 go build -trimpath -o <absolute Linux binary> ./cmd/clock-relay
ARR_CLOCK_RELAY_BINARY=<absolute Linux binary>
ARR_DOCKER_CLOCK_FIXTURE_DIR=<absolute fresh output root>
go test -race ./internal/experiment -run ClockRelayDockerLive -count=1 -v
python -m tests.docker_clock_check --input <output root>
```

Windows задаёт env через PowerShell и собирает Linux binary через WSL. Env не задан — live test skips, это не evidence. Повтор требует нового output root. Raw исключён из Git; token в artifacts не сохраняется. Нельзя принудительно удалять неизвестные ресурсы после failed ownership check.

Далее общий Compose creator/provenance/resources/run/collect/repeats, active-kill accounting/O08 и T15. T14 остаётся In Progress.
