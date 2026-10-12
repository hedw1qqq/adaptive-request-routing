# ADR 0021 — общий owned Compose run/collect

12.10.2026, T14. Scoped senior-architect plan. Статус: deployment/base owner и single-run API/coordinator реализованы; CLI/batch продолжаются. Routing/HTTP/schema1/protocol2 сохраняются.

## Граница и переиспользование

Go coordinator создаёт настоящий Compose project по generated JSON-spec, исполняет сохранённый LoadResolution и собирает raw. Reuse Config.RouterStartup/ReplicaStartup, OwnedDocker, StartDockerProducer, ProducerClock/RunClockForwarder, Controller.RunProducerEvents и бюджетные artifact writers; native adapter не управляет Docker CLI. compose.functional.yml остаётся независимой короткой fixture, не основной конфигурацией.

Целевая операция RunCompose(parent, resolution, options) выполняет один run; общий batch/repeats строится поверх неё. Options явно задают новый artifact directory, Docker context, проверенный application image, pinned image lock, source load directory, IO/time/storage budgets и purpose. Runtime/команды не получают права работать с произвольными чужими IDs. До T15/T19/budget gates confirmatory purpose запрещён. Functional/calibration/limited pilot сохраняются раздельно; успешный run не подтверждает гипотезы.

## Deployment и ресурсы

Pure builder ComposeDeployment создаёт spec без IO/runtime changes: router, N replicas, generator, clock-relay и диагностические Prometheus/Grafana. Поддержка N соответствует config; обязательный main профиль N4 не меняется. Service IDs должны быть допустимыми Compose names, data URLs должны явно соответствовать внутренним service IDs/ports; произвольные внешние endpoints общего owned запуска запрещены, их обслуживает run-native. Original normalized config не переписывается ради удобства запуска. Params берутся через --config; deployment/admin/raw paths отдельны. YAML defaults не восстанавливают policy параметры.

Три сети: data bridge для приложения/generator/диагностики с опубликованными только host127.0.0.1 admin/diagnostic ports; internal clock network только generator+relay; отдельный control bridge только relay, control port на host127.0.0.1. Probe listener не публикуется. Generator соединён с data и clock, relay с clock и control. Spec сохраняет только `${ARR_CLOCK_TOKEN}` placeholder: ephemeral256-bit token передаётся окружением invocation, исключён из logs/manifest/inspect payload. Ни resolved Compose config с секретом, ни полный Docker Env не сохраняются.

Application image готовится один раз из clean source и pinned builder/runtime; reuse для серии по image ID и source provenance. Для functional creator допускается явно supplied inspected image ID с source_verified=false; такой run не проходит scientific build gate. Это промежуточный режим, а не замена обязательного build provenance T15/T19. Generator/Prometheus/Grafana image references берутся из lock с digest; фактические image IDs фиксируются.

resources.*.cpus трактуется как CPU set, memory_mb как MiB, GOMAXPROCS из config. Сохранять requested и independently inspected CpusetCpus/Memory/image/labels/ports/networks/restart/log settings; actual GOMAXPROCS приложения из diagnostic. Generator ambient GOMAXPROCS задаётся deployment и сохраняется как request, но сам по себе не доказывает его runtime значение. Helpers/diagnostics имеют отдельные явные бюджеты и входят в environment/observer overhead. Если requested CPU IDs недоступны Docker host, fail до arrivals, без молчаливой замены. Полный resource_verified не выставлять по одному HostConfig.

Router trace/health staging находится внутри нового owned каталога. На Linux только staging-подкаталог может быть доступен nonroot container writer; родитель0700 защищает host traversal. Config/read-only source mounts отделены от writable output. Staging не является sealed raw: byte budget проверяется при ingestion, превышение invalidates run; hard disk quota/space reservation должны быть закрыты до scientific series в T15/T19. Это не обещание отсутствия transient staging overshoot.

Монтировать `/data` из отдельного `input` subdir0755, файлы0644: raw root0700 не монтируется, иначе nonroot не прочитает config. AppUID/AppGID задаются явно положительными numeric IDs: на Linux соответствуют host collector для чтения файлов0600; Windows/host root могут использовать65532 с отдельно проверенными permissions. Root user в приложении не разрешён. Deployment paths с `$`/control и scrape interval без целых ms отвергаются до IO, чтобы исключить Compose interpolation и несовместимую Prometheus конфигурацию без замены значений.

## State machine

1. Pure resolution/flags/projection/deployment validation, parent deadline и explicit budgets; затем exclusive directory + durable config/load/spec/ownership intent.
2. Fingerprint Docker context endpoint+daemon; verify empty fresh random arr-run project, pinned/inspected images. Reserve explicit host ports для restartable replicas; release перед create/start. Bind race invalidates run, без скрытого replacement/retry.
3. Compose create всех services без запуска generator. Discover full IDs, exact labels/run/role/image/network/mount/resources/ports; partial create тоже сохраняется. Fingerprint проверяется перед mutations. Не эмулировать Compose руками через fake labels.
4. Start replicas/router/relay и диагностику; readiness/boot identity и startup diagnostic/hash/projection; создаётся OwnedDocker из verified running replicas. Initialize ACK+recorder success до генератора.
5. Owned host ProducerClock + monitored forwarder, затем sole generator Start через StartDockerProducer. Source anchor через AwaitAnchor; тот же clock передаётся RunProducerEvents. Forwarder failure, producer failure и timeline failure отменяют зависимые задачи и joins; никаких новых попыток внутри run.
6. Producer summary/actual exited0 + timeline completion; measurement completion проверяется отдельно по source/summary границам и остаётся unknown, если свидетельств недостаточно. Нельзя превратить source последний arrival или host Wait в точный конец measurement.
7. Graceful app stop/drain, inspect фактическую остановку; получить retained stdout/stderr, traces/health/metrics/timeline/process snapshots. После всех joins payload fsync/hash; physical boot/accounting/loss validation относится к collector/T15. Failure/abort сохраняет partial receipt и известные данные.
8. Cleanup использует independent bounded context после parent cancellation. Inspect daemon/full IDs/run/roles/images/generations/networks перед stop/remove; удалять только доказанно принадлежащие run ресурсы. Окончательно проверить отсутствие своих containers/networks; uncertainty сохраняет unresolved IDs, не превращается в cleanup success.

Stop/start events используют существующий OwnedDocker, стабильный host admin port и readiness отдельно от Start. Kill под нагрузкой исполняется для инженерной проверки, но unknown physical tail сохраняется null; O08 scientific eligibility отдельно, без выдуманных terminals.

## Collector, repeats и проверка

POSIX permission correction: Prometheus работает UID65534, поэтому generated config монтируется из отдельного input/prometheus.json0644; root0700 и private hashed prometheus.json0600 не расширяют права. Input copy содержит только не секретную generated scrape config, bind read-only. Функциональная fixture owner также готовит эту copy. Failure на старом mount подтверждён реальным stderr; Windows/NTFS успех не заменяет Linux permission test. [Evidence](../development/t14-compose-run-verification.md).

Raw payloads остаются неизменными; stdout/stderr разделены, source markers/client rows/summary сохраняются до parsing failures. Application logs и lifecycle domains коррелируются по run/replica/boot/sequence; matching counts не заменяет proof completeness. Receipt отделён от T15 manifest и precision gates; unknown clock error/H2 timing остаются explicit null/false.

Batch запускает jobs serial по canonical paired order, fresh state/project/run_id. При внешнем invalid повтор whole block новым run_id; после двух consecutive invalid cell/block остановить зависимую серию. Policy-dependent generator drops не отбираются до удачного исхода. Budget authorization и freeze prerequisites остаются отдельными guards.

Verification: pure JSON topology/config/uint64/zeros/pins/secret placeholder/ranges negatives; fake Docker ledger для foreign IDs/partial create/daemon switch/cleanup failure; actual pinned Compose with non-default config + k63probes/control phase/state/stop-start/parent interruption, independently recomputed Python raw/ownership/resource checks. Race/full contract suite/CI. Не закрывать T14 по одному builder или успешному Docker exit.
