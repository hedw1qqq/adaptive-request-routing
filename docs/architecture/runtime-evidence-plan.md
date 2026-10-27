# T15 — план runtime и ресурсов

26.10 checkpoint: [ADR0062](../adr/0062-compose-cpu-bandwidth-requests.md) закрывает пробел created HostConfig bandwidth requests; strict Go readback и Python policy runtime_resources_v2 реализованы. [Local/legacy evidence](../development/t15-runtime-resource-verification.md) не закрывает inherited/runtime enforcement, coverage и научную приёмку. Отсутствие новой optional группы в старых raw остаётся UNKNOWN.

13.10.2026, актуализирован 15.10.2026. Scoped senior-architect plan, продолжение ADR0023/0027. Ниже отмечены реализованные слои и оставшаяся приёмка multi-domain runtime evidence. Public routing API1 и policy semantics неизменны.

## Требование и границы

15.10.2026: multi-domain verifier добавлен по [ADR0032](../adr/0032-runtime-resource-verification.md), [evidence](../development/t15-runtime-resource-verification.md). Он связывает все domains и выдаёт separate runtime/resources/coverage gates. Фактические unknown fields и недостаточная sampling coverage на shared host не устранены наличием verifier. Реализация canonical/native-batch/index остаётся следующей; main prerequisites измеряются и фиксируются отдельно до серии.

Для переноса run нужны actual OS/kernel/CPU/RAM/virtualization, Docker/Compose versions, эффективные ограничения контейнеров, actual app GOMAXPROCS и resource samples. Сейчас settings.json содержит проверенные HostConfig requests, startup-observations — actual app GOMAXPROCS; app resource-samples.jsonl реализованы по ADR0029, engine/runner environment — по ADR0030. Полного multi-domain runtime/resource coverage proof ещё нет. Source binding отдельно и не заполняет эти пробелы. Runner на Windows и Docker Linux engine — разные machine domains; нельзя записать характеристики Windows как характеристики Linux workload host.

## Модули и данные

14.10.2026: bounded reader/admin endpoint/schema и independent per-process audit из пункта2 реализованы по [ADR0028](../adr/0028-linux-runtime-observation.md); [actual evidence](../development/t15-runtime-observation-verification.md). App sampler и offline paired-stream audit добавлены по [ADR0029](../adr/0029-owned-runtime-sampler.md), [evidence](../development/t15-runtime-sampler-verification.md). Generator/auxiliary samples, coverage и global gates пока не реализованы.

Engine/runner environment observations до/после collection добавлены по [ADR0030](../adr/0030-run-environment-observation.md), [actual evidence](../development/t15-environment-verification.md). Они связывают отдельно наблюдаемые domains с owned run, но unknown virtualization/power/isolation, generator/auxiliary resource capture, full coverage/runtime verifier и canonical seal остаются открытыми.

15.10.2026: [ADR0031](../adr/0031-owned-engine-stats.md) добавляет local Engine stats client и supplementary serial generator/auxiliary sampler с separate cgroup-domain raw/projection files. Independent engine_stream_consistency gate сверяет ledger/settings/generation/counters/paired streams; explicit unavailable fields/partial collection дают unknown. [Evidence](../development/t15-engine-stats-verification.md). Следующий обязательный пункт — multi-domain runtime/resource coverage verifier с заранее заданной functional/pilot/main coverage policy. Наличие samples не подтверждает полноту measurement interval или отсутствие observer effect; canonical/native-batch/index остаются open.

1. RunCompose/ComposeOwner: до arrivals сохранить whitelisted engine/context/version observation и runner-host observation; повторить identity после collection до cleanup. Без полного Docker inspect, Env, credentials, hostname/user paths. Identity mismatch/IO — typed artifact failure. Ограничить размеры каждого command/document и общий artifact budget, применять существующие ownership/daemon checks.
2. Linux runtime reader в internal/observability: bounded read-only proc/cgroup observations для router и replicas; фактические affinity/effective cpuset, memory limit, CPU counters/throttling и memory counters, kernel/architecture и CPU model. Рассмотреть cgroup v1/v2 явно; unsupported/missing counter возвращает null с reason, не zero. Использовать имеющуюся diagnostic/admin boundary, не добавлять параметры policy. Конкретный HTTP/diagnostic transport и schema принять отдельным ADR до кода после проверки существующих startup contracts.
3. Runner sampler: один serial bounded lifecycle с cancellation/join; stable component identities и boot/generation boundaries при stop/start. Сохранять resource-samples.jsonl по schema1: host monotonic offset + UTC, CPU seconds/RSS/throttling/host load, unavailable=null. Для generator и auxiliary services нужен отдельный Docker observation path; app RSS и container working set нельзя называть одной метрикой. Не вычислять fake cumulative delta через restart/reset. Raw samples и соответствующие origins/definitions сохраняются вместе.
4. Offline runtime verifier: повторно сверять config/compose/settings/startup/kernel runtime/host identities и coverage samples; выводить independent runtime и resource gates с reasons и scope. Resource request не enforcement proof. Unknown power plan/virtualization/isolation или отсутствующие counters остаются явно неизвестными. Правила требуемой coverage и допустимых unknowns для functional/pilot/main зафиксировать до main runs, не подбирать после результата. Source/runtime/precision/completeness/science независимы.
5. Canonical manifest по schemas/v1/manifest.schema.json формировать лишь после полного verifier; из неизвестного обязательного machine поля нельзя создавать guessed value. Missing prerequisite сохраняет unsealed verification report. Новый immutable evidence version хранить отдельно, существующие raw/receipt не backfill.

## Риски и проверки

- Resource sampling может менять нагрузку: фиксировать cadence/latency/missed samples и проверить observer effect в отдельном functional/pilot контрасте; H5 не выводить из shared CI.
- Docker Desktop virtualization и host contention: наблюдать engine domain отдельно, отсутствие гарантий isolation отмечать; shared functional host не становится preregistered main machine.
- cgroup paths/mounts: никаких произвольных read paths из конфигурации, traversal/symlink/oversized/malformed values отклонять. Race restart не смешивает boot counters.
- Сбор samples не должен удерживать policy mutex или скрывать cancellation. Перед финальным hashing sampler обязан завершиться.
- Checks: fixed proc/cgroup v1/v2 fixtures, missing/unlimited/oversized/malformed/permission-denied; wrong cpuset/memory/GOMAXPROCS/daemon/container/generation; counter reset and skipped sample; cancel/collection budget and file-write failures; full race/contract suite; actual owned normal+restart run и independent Python audit; fresh whole-boundary review и hosted CI.

## Порядок реализации

1. Сверить текущие startup/admin/schema контракты и принять ADR с transport, domains, counter definitions и main prerequisite policy.
2. RED→GREEN bounded runtime reader и whitelisted observations; актуальные kernel/Docker contracts проверять по первоисточникам при использовании.
3. Интегрировать sampler/cancellation/boot identity/budget, не ослабляя error classification.
4. Offline runtime/resources verifier и meaningful negative tests.
5. Actual fixtures, независимая сверка, commit/push/CI и обновление T15 evidence. Затем canonical manifest/seal, native/batch/index. T15 остаётся In Progress до всей приёмки ADR0023; длительная серия требует отдельного бюджета.
