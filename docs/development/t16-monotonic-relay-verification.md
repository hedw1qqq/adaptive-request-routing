# T16 — actual SDK в private Docker clock relay

23.10.2026, [ADR0054](../adr/0054-monotonic-clock-relay.md). Реализован explicit mono relay/forwarder/DockerProducer path; основной creator/RunCompose/CLI/batch/collect/source/runtime/canonical pipeline ещё требует интеграции. Это functional evidence, не научная калибровка.

## Поведение

`NewMonotonicClockRelay` использует прежний bounded/authenticated one-off relay с отдельным path/schema. Epoch и sent ns закреплены за тремя последовательными probes; raw probe/ACK bytes сохраняются, в Unix ms не преобразуются. Ready mono имеет clock_source, legacy wire прежний. `RunClockForwarder` выбирает формат по constructor mode host clock и возвращает его настоящий ACK. Никаких relay timestamps, retry или fallback.

`clock-relay --clock-source k6_go_monotonic_spike_v1` явно включает ns mode; default=legacy, unknown mode rejected до listen. `DockerProducerOptions.ClockSource` допускает пустой legacy либо тот же ns source; path/args/typed stream/await согласованы. Identity/image/daemon/generation/labels/rotation/exit/cleanup проверки прежние. Source/mount provenance — ответственность creator/T15; выбранный mode и base image **не доказывают**, какой custom executable исполнялся.

## Фактические проверки

Go unit/HTTP/race checks: auth/path/null/unsafe/extra/source/order/epoch/replay/ACK identity, original byte equality, pending Close, mode/command rejection до container start. Actual SDK Docker fixture использует production DockerProducer, host forwarder/ledger и два owned network segments: generator только в internal clock network, helper дополнительно в control bridge с loopback publication.

| Fixture | Записи | Исход |
|---|---:|---|
| Mono complete | 300clients,1summary,3probes | Все client outcomes=transport_error к заведомо недоступному127.0.0.1:1; binding conditional, science=false |
| Mono bad credential | 0clients,0summary | Setup rejected, producer/forwarder joined |
| Legacy complete | 300clients,1summary,3probes | Старый source/binding/raw/lifecycle прошёл независимый Python audit |
| Legacy bad credential | 0clients,0summary | Старый fail-before-work контракт сохранён |

Python сопоставляет raw и structured stream, source/summary/counts, mode/command/owned generation, networks/helper lifecycle и самостоятельно пересчитывает conditional ns interval. Для failed setup допустимы created→running→exited и created→exited→exited: процесс иногда завершался до post-start observation; running не синтезируется. Read-only SDK mount observed отдельно; reference hash/descriptor проверены до/после. Windows audit WSL paths использует explicit `--reference-root`, raw paths не меняет.

Независимый daemon query подтвердил отсутствие containers/networks завершённых mono/legacy и initial failed projects. Go full tests/vet/build, Linux full+external-consumer race PASS; Полный Python suite завершён:363tests OK/2Windows skips; log сохранён отдельно после snapshot, в котором suite ещё был running. CI925b514/39985704556 all3SUCCESS относится к предыдущему native milestone; новый CI включает actual Docker mono step и проверяется по следующему commit.

## Воспроизведение

Из WSL/Linux, новый output path, pinned Go1.27.2 и ранее собранный SDK descriptor/executable:

```bash
mkdir -p tmp
CGO_ENABLED=0 /home/igor/.local/share/arr-toolchain/go/bin/go build -trimpath -o tmp/clock-relay-static ./cmd/clock-relay
CGO_ENABLED=1 ARR_CLOCK_RELAY_BINARY="$PWD/tmp/clock-relay-static" ARR_MONOTONIC_K6_BINARY="$PWD/experiment-data/calibration/k6-clock-tool-release-20261023/k6-clock-spike" ARR_DOCKER_MONOTONIC_CLOCK_FIXTURE_DIR="$PWD/tmp/mono-clock-new-fixture" /home/igor/.local/share/arr-toolchain/go/bin/go test -race ./internal/experiment -run '^TestMonotonicClockRelayDockerLive$' -count=1 -v
```

Host audit из Windows:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.monotonic_docker_clock_check --input tmp/mono-clock-new-fixture --reference-root experiment-data/calibration/k6-clock-tool-release-20261023
```

Helper собирается с CGO0 для distroless/static; race owner требует CGO1. Первая локальная попытка нарушила build precondition (dynamic ELF, CGO1) и helper exited255 до создания generator. Следующая команда ошибочно распространила CGO0 на race owner и была отклонена Go до запуска теста. Исправлен driver по существующему CI примеру, production logic ради результата не ослаблялась. Failed raw/build info сохранены, owned cleanup подтверждён. Не считать эти попытки scientific invalid runs или успешными probes.

## Хранение и границы

`experiment-data/functional/monotonic-docker-clock-20261023` — initial failure,6files/manifest SHA `2c13f60ccae445adfd95b3708bba584eaf77924dd74e22ff870a878c111c03ce`; `monotonic-docker-clock-static-v2-20261023` — positive/bad-token,25files/manifest SHA `f7b3366be5e8a80adc112dffa7d8ac8fb6a9f93ce1d5e26506f6b5888724878f`; `legacy-docker-clock-regression-20261023` —21files/manifest SHA `ff3c3d90759982e27bab6cee5a410dc7a77c965d3df43dd5ec820c654ff6dda0`; `monotonic-relay-checks-20261023` —32source/log/build-info files, manifest SHA `0e2875222275d84c19f27735d375126ebaa0dcb9d22ce9e281aaa2e2532223cb`. Base925b514+dirty snapshots, source_verified=false. Все roots имеют SHA256SUMS, локальная копия не независимый backup.

Далее reuse этих adapters при интеграции creator/RunNative/RunCompose/CLI и readers, затем actual replicated-service SDK run до matched pilot. Generator binary/source/mount provenance ещё не scientific PASS. Conditional width не absolute clock error; C_ref/headroom/precision/relative drift/H1/H2 gates прежние, T16 открыта, main не запускалась.

Final catalog `experiment-data/manifests/t16-monotonic-relay-20261023.json`,95files/SHA `4f852f8897d2b681361af48b0869382076d395a9a7d1238f2df79d04bc77f701`, связывает failed/positive/legacy raw, исходники/build info и completed Python evidence. Checksums перепроверяются перед commit; earlier raw не переписывался.
