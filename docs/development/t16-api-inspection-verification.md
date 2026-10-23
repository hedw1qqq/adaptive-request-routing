# T16 — уменьшение накладных расходов collectors

24.10.2026. [ADR0057](../adr/0057-bounded-api-inspection.md). Периодические app-runtime и engine collectors используют versioned read-only Engine API через закреплённый local socket/pipe. Bootstrap и управление ресурсами остаются через CLI. Routing policies, HTTP work, seeds, deadlines и нагрузочная модель не изменены.

## Проверяемое поведение

Private client допускает только registered container IDs и ограниченные GET paths, проверяет daemon ID до/после inspection, сохраняет прежние identity/image/labels/restart/generation/port проверки. Endpoint захватывается при bootstrap; позднее изменение Docker context не переключает reader на другой endpoint. Ошибка API терминальна, fallback/retry отсутствуют. Response ограничен64KiB и5s; неизвестные API fields игнорируются, используемые поля проверяются по типам. Полный inspect body, Config.Env и произвольные labels не сохраняются. В артефакты попадает прежний dockerInspection whitelist.

Metadata содержит optional полную группу inspection_transport/inspection_api/inspection_endpoint_sha256. Новые collectors записывают pinned_local_engine_api_v1; старые записи без группы поддерживаются. Partial/unknown groups, различие app/engine endpoint/API и несоответствие engine samples отвергаются.

Go-проверки покрывают malformed/null/type/duplicate/oversize/UTF-8, foreign ID/image/role/restart, daemon change, cancellation и отсутствие retry. Отдельные tests после bootstrap заменяют CLI invoke на ошибку: engine и app fetch должны проходить через API. Runtime port/generation validation и owned transitions сохранены. JSON projection не содержит synthetic Env. Все изменения ограничены collectors; public routing API и внешний consumer сохранены.

## Промежуточная реализация сохранена

Первые четыре actual runs api-inspection-{stock-cli,sdk-cli,sdk-faults,sdk-cli-interrupt}-20261024 завершились как functional checks. Позднее отрицательный app test обнаружил остаточный CLI verifyDaemon в общем helper, хотя сам inspect уже использовал API. Эти runs **не являются проверкой окончательного API-only periodic path**. Исходники, CLI binary, logs и failed test сохранены в functional/api-inspection-intermediate-source-20261024. Guard перенесён в legacy CLI factory; production API factory подтверждает daemon через API. Затем запущены четыре новые проверки с теми же параметрами в отдельных v2 paths. Предыдущие данные не редактировались.

## Окончательные actual runs

Все roots ниже находятся в ignored experiment-data/functional; имя начинается с api-inspection-v2- и заканчивается -20261024.

| Root | P / A / drops / gap | Клиентские исходы | Проверка |
|---|---|---|---|
| stock-cli |390 /389 /0 /1 |346success,43queue_full | Completed;54payload hashes; raw/clock/config/ownership/cleanup audit |
| sdk-cli |390 /390 /0 /0 |347success,43queue_full | Completed;58hashes; client=router=physical390 |
| sdk-faults |900 /900 /0 /0 |835success,62queue_full,2transport_error,1deadline | Все state/state/stop/start applied;900router attempts,897physical; events UNKNOWN для3attempts без physical |
| sdk-cli-interrupt |Closure не утверждается |104clients:78success,26queue_full;248router/physical terminals | Aborted;57hashes; planned not-attempted события сохранены; events UNKNOWN из-за client cancellation |

Independent same-daemon queries подтвердили удаление owned containers/networks **всех восьми** intermediate/final runs. Queue_full и transport failures не скрыты нулём generator drops. Это функциональные проверки на shared CPU0/16VU, не калибровка или matched algorithm study.

## Описательные наблюдения overhead

Сравнение ниже относится к отдельным local runs, без повторений/контроля всей фоновой нагрузки. Оно не является causal performance result или проверкой H1–H3. App metric = median(verified_offset_ns − sent_offset_ns): включает HTTP runtime request и последующую проверку, **исключает pre-inspection**. Engine metric = median полного recorded read duration. Source/counts/формула сохранены в functional/api-inspection-verification-20261024/comparison.json.

| SDK CLI run | App support, median ms | Engine read, median ms | App/engine skipped ticks |
|---|---:|---:|---:|
| До изменения, monotonic coordinator CLI23.10 |510.262237 |1007.128054 |12 /4 |
| Intermediate: API inspect + оставшийся app CLI guard |510.1834045 |76.512380 |7 /0 |
| Final v2: periodic API-only |27.564277 |74.014136 |0 /0 |

Для stock final app median27.316509ms, skips0/0. Final fault и interrupt тоже skips0/0. Нулевые skips не доказывают global resource coverage: general verifier оставляет generator.missing_left_bracket / missing_right_bracket для коротких functional phases, а machine/isolation/effective affinity/GOMAXPROCS auxiliary components остаются UNKNOWN. Sampling policy не ослаблялась; последующий protocol/phase design должен отдельно обеспечить наблюдения вокруг measurement window.

## Воспроизведение и приёмка

App image тот же sha256:237df38cd4d2d0a76f3cbd38bc45c2a0a74cafea845eab58876b337976f05efd; modified host CLI собран Go1.27.2 с race в tmp/experiment-api-inspection-v2-20261024. Exact script/commands/source/binary/logs сохраняются в local evidence. Existing TestRunComposeLive (mode cli) и TestRunMonotonicComposeLive (cli/faults/cli-interrupt) используются без изменения workload parameters или acceptance assertions. Python checks — tests.compose_run_check / tests.monotonic_run_check с --verify-daemon, SDK reference проверяется отдельно.

Go full tests/vet/build и Linux full+consumer race PASS; Python374tests OK/2Windows skips, включая optional metadata/legacy negatives. Старые generator transition tests перенесены с CLI hook на фактическую API inspection boundary; assertions о stale generation/zero work сохранены. CI этой ветки проверяется отдельно. PR31 с coordinator/readers слит в main как eff71aa после all3SUCCESS для67f9ddb; collector change — отдельная ветка codex/t16-collector-api-inspection.

T15/T16 остаются In Progress. C_ref=null; external SDK source/build/dependency retention, precision/native H2, generator brackets и нормативная calibration/headroom/warmup/matched pilot открыты. Source/resource/science flags не повышены, independent backup отсутствует по решению автора. Main series не запускалась.

Local catalog manifests/t16-api-inspection-20261024.json:644files/63512782bytes, SHA-256 9d12f38802f157e8b1dfa0fc696ce486d2b18bb90717dd06cf0b7c0dcb671337. Listed bytes/hashes повторно сверены; рядом .sha256. Каталог включает8runs, intermediate/final source+CLI binaries, failed/passed logs, commands, comparison и official API spec. Raw остаётся локальным и immutable; это не независимый backup или source/science attestation.
