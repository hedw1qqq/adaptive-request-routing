# T16 — ограниченная калибровка на локальном ПК

22.10.2026, scoped plan по senior-architect. Автор выбрал Windows/WSL/Docker Desktop и local-only storage. Нормативные methodology/metrics/protocol2 и алгоритмы не меняются.

Checkpoint24.10: SDK host/runner/source/batch integration выполнены (PR35 merged04aa9ae). [Direct monotonic replica1 probe365/375×3](../development/t16-monotonic-replica-calibration.md) завершён; all66 600client records закрыты/D0, raw/physical/cleanup и export verified, final C_ref=null. Далее остальные replica IDs и четыре одновременных равных потока в согласованном final resource profile, generator headroom/warmup и matched pilot. Старые этапы clock diagnosis ниже — история, их не выполнять заново без нового основания. Systemd-timesyncd restored active/enabled, новые service interventions не разрешены автоматически.

## Ближайшее изменение

26.10 [Четыре равных direct-потока](direct-equal-flow-plan.md) реализованы по ADR0061: один producer epoch, явный target mapping, global/per-target accounting и actual resource readback. [Короткий smoke/replay](../development/t16-equal-direct-verification.md) прошёл; final-profile capacity qualification ещё открыта. Individual группа24.10 остаётся operator-stopped;26.10 разрешены новые ограниченные измерения и завершён audit седьмого сохранённого run без повторной нагрузки. Старую группу не возобновлять автоматически.

`scripts.calibration_direct` запускает **одну** выбранную replica без router, существующий pinned k6/workload.mjs и bounded FIFO/workload. Reuse compose_functional для pinned images, fresh project ownership, команды/порты/readiness/cleanup и parser; replica_observation/cohorts для offline проверки/расчёта. Новый coordinator общего назначения, Go service или raw schema не нужен. Отдельный Compose override задаёт explicit worker/queue/demand/seeds, guest CPU sets, quotas/memory и generator VUs; base functional Compose не редактируется.

Входы: replica ID, rate, warmup/measurement duration, VU, seed и непересекающиеся guest CPU sets. Validate до mkdir/start, ограничить число запросов/время/размер данных. Output: свежий experiment-data/calibration/<id>, exact plan/override/resolved Compose, observed source commit/dirty status, image ID/settings, engine/runtime observations, original k6/stdout/stderr и replica boot/terminal/shutdown rows; descriptive report, manifest/SHA. Retain failures и cleanup report. Source commit observation не attestation, guest affinity не отсутствие host contention, checksums не backup.

Direct clients сопоставляются с physical replica по request_id; router rows отсутствуют и не синтезируются. Missing terminal/boot, duplicate ID, writer loss, malformed responses или generator accounting contradiction не становятся PASS. Обычные SUT errors сохраняются как исходы. Когорты выбираются по client send offsets [warmup,end), drain completion включены; nearest-rank full-call/native интервалы не смешиваются. Native absolute error остаётся unknown.

## Проверка и ограничения

- Unit/negative tests: rate/time/VU/event/CPU bounds до mutations; exact endpoint/commands; client↔physical IDs/outcomes и dropped/accounting completeness; hand-known cohort arithmetic и failed observation не success.
- Реальный bounded direct probe: сначала200rps,10s warmup+20s measurement,32VUs, replica c4/Q64/demand10ms; guest CPU0 и generator8–11 (проверить наличие на daemon), quotas1/2CPU, memory512MiB/2GiB. Это engineering probe; VU32 **не** утверждается выбранным по capacity methodology или пригодным для основной серии.
- First probe проверяет путь и даёт реальные наблюдения для следующей сетки. Окончательная C_ref требует direct sweeps каждой реплики и четырёх равных одновременных потоков, pass/fail bracket≤5%, всех трёх повторов и generator headroom; этот single-target adapter их не подменяет. Затем overhead/warmup/accuracy и matched pilot1001–1003, V01/V08 из действительных inputs.
- Scientific E06b/O08, source/runtime qualification и precision gates остаются самостоятельными. Не объявлять T16 завершённой по одному probe; main/freeze отдельно.

## Implementation checklist

1. Реализовать bounded single-target adapter поверх существующих utilities, без изменения main runner.
2. Проверить inputs/reconciliation/calculation на малых данных и simulated failures.
3. Запустить один реальный probe; inspect raw/daemon cleanup, verify hashes и сохранить численные наблюдения с ограничениями.
4. По наблюдениям перейти к direct calibration grid и generator capacity; не повторять T18/готовые policy tests без дефекта.

## Следующий bounded шаг — быстрый endpoint и генератор

`--target-mode fast` использует ту же replica/HTTP/FIFO/256-byte response с deterministic demand1ns (минимальный допустимый positive delay), а не новый сервис. Это **near-no-op**, с ненулевыми timer/HTTP/logging costs; фактические queue/service spans и CPU реплики нужны для проверки, что endpoint не стал bottleneck. Default `replica` остаётся10ms. Профиль/seed/CPU/VU сохраняются явно; fast runs не входят в C_ref sweep и не подставляются в native H2 reference. Политики/API/schema main не меняются.

Опциональный `--observe-generator`: отдельный bounded observer thread вызывает существующий Docker CLI `stats --no-stream --no-trunc` для owned generator name и сохраняет supplementary JSONL с request brackets/raw CPU percentage/cgroup memory, включая unavailable attempts. Main stdout collector продолжает читать без пауз. Stop/join обязателен до manifest и cleanup; collector errors не маскируют generator failure. Docker memory usage не RSS, observer clock не client clock; sampling не attestation и не полный resource coverage gate. Default без observer сохраняет путь прежних replica probes.

Изменения: calibration_direct.py (input/mode/projection, observer lifecycle, descriptive queue/service); focused tests fast/default negative inputs, span arithmetic, joined observer failures и retained generator errors; CLI guide/status. Не создавать новый runner/verifier/service. Первый fast probe:3000rps,10+20s,512VUs, quota2CPU/2GiB generator на8–11 и quota1CPU/512MiB replica на0; target90000requests в существующем bound100000. После него проверить raw, settings, observed CPU/memory и endpoint spans. Это предварительная проверка диапазона, не окончательный headroom: frozen λ_max/VU, длительный sweep и repeatability ещё не установлены. Ordinary errors/drops/invalid сохраняются, C_ref/precision/scientific eligibility не повышаются.

Первый probe дал planned90000/actual87682/drops2051 (неучтённый pacing gap267), sampled CPU≈200% при quota2. Следующий **тот же** fast target/rate/VU/seed/memory/affinity, но generator CPU quota4 проверил предполагаемое ограничение по quota. `--generator-cpu-quota` — целое1–4, не больше размера generator CPU set; default2 сохраняет прежние profiles. Оба attempts/source snapshots сохранены, это не post-hoc изменение confirmatory config. Даже при устранении drops окончательный headroom остаётся отдельной T16 приёмкой.

Оба probes завершены, physical completeness/hash/cleanup подтверждены; quota4 убрала reported drops, но сохранила residual13. Общий generator end guard по [ADR0050](../adr/0050-generator-end-guard.md) исправляет runtime cutoff внутри имеющегося drain, без изменения logical demand/primary windows/tolerance. Изменены load/core.mjs+selftest, interfaces/guide; существующие Go resolution/verification contracts и источники raw прежние. Два контрольных quota4 attempts дали P=A90000/D0, но C89999/exit110 из-за backward client clock. Failure diagnostic во втором сохранил delta−1ms. Все attempts/планы/source snapshots/hash/cleanup сохранены, [подробности](../development/t16-calibration.md). Нагрузочные повторы данного профиля остановлены после двух consecutive invalid до clock diagnosis; separate clock-only4million reads без regression не accuracy PASS. Не менять clock source/schema или повторять до удачного исхода молча. Дальнейший clock-chain план при необходимости оформить явно; independent engineering может продолжаться.

## Следующая диагностическая развилка

Отдельная8s Go-проба воспроизвела общий wall correction≈−1.933ms при положительных monotonic intervals. Actor не установлен; systemd-timesyncd в Ubuntu active/enabled, но факт работы службы не доказывает причинность. Pinned k6 currentTestRunDuration также wall-based. Measurement contract пока не менять; invalid raw не исправлять.

Автор явно разрешил **одну** короткую проверку остановкой Ubuntu-22.04 systemd-timesyncd с восстановлением. Она выполнена22.10: исходное active/running/enabled сохранено, `systemctl stop/start` только этой службы; unit files/enable/NTP config/ручной clock set/WSL shutdown/Windows services не менялись. Original state восстановлено и readback проверен; service-off interval41.86s. Controlled8s diagnostic повторно наблюдал общий wall correction≈−2.4593ms,0negative monotonic; остановки этой службы недостаточно. [Raw/report/hashes](../development/t16-calibration.md). Разрешённый trial завершён, не является разрешением на последующие изменения системных служб.

Clock actor по-прежнему не установлен; этот trial не доказывает отсутствия любого влияния timesyncd, но опровергает достаточность её остановки для наблюдавшейся проблемы. Не повторять до PASS и не отключать другие службы автоматически. Новые изменения системных служб за пределами workspace требуют соответствующей авторизации: общий WSL clock может затронуть другие процессы. Доступны read-only diagnosis и независимые engineering tasks; source/runtime/precision/headroom/science gates не повышаются. Следующий технический выбор — явно спроектировать monotonic full-call/offset source при сохранении interval definition и валидаторов; k6 native wall-based precision остаётся отдельной задачей. Не начинать main на заведомо невалидном wall-clock профиле.

## Scoped design следующего clock milestone

23.10 feasibility checklist1–3 проверен: versioned [SDK tool](../../tools/k6-clock-spike/README.md), native/Docker4VU fixtures и natural-wall diagnostic подтвердили доступность shared monotonic epoch/scenario origin; [evidence](../development/t16-calibration.md). Это не принятие нового main clock contract. Следующий bounded integration — direct calibration opt-in с explicit monotonic ns source/anchor, shared request logic и legacy compatibility; до его кода принять отдельный scoped ADR. Затем общий Go/Python binding/runner/source provenance. Не выдавать successful SDK build за готовый пилот.

Это **план технической проверки**, а не принятое изменение protocol2/clock contract и не реализованная extension. Prior ADR0005/0013 действуют до явного решения. Full-call по-прежнему охватывает весь HTTP call, включая blocked/connect/send/wait/receive; native HTTP и H2 не подменяются full-call. Public routing/HTTP v1, policies, workload identities, single upstream attempt и logical arrivals не менять.

| Вариант | Объём / ограничение | Решение для следующего шага |
|---|---|---|
| Продолжать менять host services | Actor не установлен, единичный trial не помог; системное влияние вне repo | Не продолжать автоматически |
| Узкий pinned k6 clock module | Сохраняет генератор/HTTP/scheduler; нужен custom binary и явные monotonic source/binding contracts | Сначала bounded feasibility spike без замены main producer |
| Собственный Go load generator | Повторная реализация arrival scheduling/VU/drop/HTTP/accounting и больше новых угроз валидности | Отложить, пока узкий вариант не признан непригодным |
| currentTestRunDuration | В закреплённом исходнике UnixNano subtraction | Не использовать как monotonic workaround |

Проверенный API-предшественник: pinned [modules.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/js/modules/modules.go), exact SHA `8cc064899b6c495e5237d38f5b73471fe9c69448787e1110640ea9b712620f98`: Module.NewModuleInstance(VU), Instance.Exports(), VU.Context()/Runtime(). Pinned execution.go обращается к lib.GetScenarioState(context).StartTime, но сохранение/пригодность monotonic component этой StartTime ещё проверить exact executor source и actual runtime, а не предположить по имени. Master/current docs не заменяют pinned API; release2 использует Go module path с /v2.

Затрагиваемые области при успешном spike: отдельный tool module/build provenance, load/core/workload clock adapter; internal experiment producer clock handler/decoder/binding/relay и offline Python clock verifier; строгие internal clock schemas, source/image locks, native/Docker tests и precision docs. routing и HTTP work envelopes остаются прежними. Нельзя незаметно записать process-monotonic/виртуальное время в поля *_unix_ms либо выдать custom binary за неизменённый release archive. Изменения internal schema/compatibility и artifact identity явно закрепить новым ADR **до** integration; legacy raw читать прежним verifier/source и не переинтерпретировать.

Feasibility checklist:

1. Exact pinned-source/API/build review; минимальная in-process clock module без сетевого time service, фонового polling и per-request IO. Shared epoch между VUs и monotonic scenario origin должны быть проверяемы, а не оценены через stdout receipt/Date.now.
2. Отдельный ignored output: exact module source/dependencies/toolchain/base commit/build command/custom binary SHA/identity, bounded sample budget. Пока без замены toolchain.lock/default producer/manifest gates. Проверить current k6 loader/build support локально; не изобретать registration syntax.
3. Тесты clock adapter: repeated reads, multiple VUs/scenario origin, setup отсутствующий scenario state, safe integer/units/overflow, injected backwards wall при сохраняющемся monotonic time. Не менять системные часы ради fixture.
4. Если spike пригоден, принять отдельный scoped ADR: authoritative offset/full-call fields/clock-source discriminator, setup probe ACK/anchor/binding units, strict legacy/new decode, lifecycle и source image provenance. Unknown uncertainty остаётся null; нельзя объявить один источник часов для Windows host и Linux guest.
5. Сначала Go/JS/Python fixed vectors и negative/replay/unknown-source/schema/precision cases, затем actual native/Docker clock binding/phase/complete accounting и real bounded fast probe с сохранением всех invalid predecessors. Observer overhead и drift/host-domain alignment измеряются отдельно.
6. Native k6 Response.timings.duration пока wall-based: H2 остаётся measurement-limited до самостоятельного обоснованного precision gate. Успех monotonic full-call spike не означает готовность C_ref/H1/H2/H3/T16/main. Новое решение/источник фиксируется до пилота/freeze, historical data не смешиваются с новым source как однородные измерения.

## Checkpoint23.10: direct integration выполнена

[ADR0051](../adr/0051-monotonic-direct-calibration.md) принят и реализован. Actual smoke1000 и bounded fast3000rps/512VU90000requests завершены с закрытыми client/physical records и0drops; [evidence](../development/t16-calibration.md). SDK/direct source не заменяет main producer. Следующий scoped step — общий monotonic binding/runner/source provenance, затем нормативная калибровка и matched pilot. Не повторять feasibility/direct scaffolding и старую clock-invalid сетку. Timesyncd trial закончен, новых service interventions нет; H2 accuracy остаётся отдельным gate.
