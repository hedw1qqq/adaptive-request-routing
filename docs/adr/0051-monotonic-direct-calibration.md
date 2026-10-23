# ADR0051 — opt-in monotonic full-call для прямой калибровки

Принято23.10.2026 после [SDK feasibility](../development/t16-calibration.md), scoped plan по senior-architect. Это смена технического источника времени для явно выбранного direct path, не формул алгоритмов/гипотез/порогов protocol2. Public routing/HTTP v1, single attempt, request identity и logical arrivals неизменны.

## Основание и граница

Текущий ПК воспроизводит wall corrections; остановка timesyncd не помогла и служба восстановлена. Pinned k6 native timings и currentTestRunDuration wall-based. SDK clock tool доказал доступность shared monotonic epoch/scenario StartTime, включая actual native/Docker execution и observed wall regressions, но не absolute accuracy. Изменение host services/новый генератор не требуются.

Default stock producer/legacy marker/Go host binding пока сохраняются. Новая опция direct adapter `--monotonic-k6-binary` использует exact executable с completed builder descriptor, SHA и Linux ELF check. Artifact reference повторно проверяется после run. Другие/несовпадающие descriptors не допускаются; это identity/integrity, не source attestation. Новая ветвь не является main runner backend и не допускает ARR_CLOCK_ENDPOINT/TOKEN: monotonic host binding ещё не реализован.

## Контракты

- `k6/x/arrclock_spike`: immutable process epoch ID; nowNS/scenarioOriginNS безопасные integer ns, monotonic component обязателен. Настоящий scene origin — Go ScenarioState.StartTime из pinned executor, не Date.now/launch/stdout. Системные часы не меняются.
- Full-call остаётся bracket непосредственно вокруг единственного HTTP call, включая blocked/connect/send/wait/receive; JSON validation/logging вне него. `client-event` schema1 сохраняет прежние ns offsets/alias duration. Отправка/terminal считаются относительно actual scenario monotonic origin. Backwards/unsafe/inconsistent time invalid, без clamp/синтетического terminal.
- Новые schema1/protocol2 `producer-monotonic-anchor` и `monotonic-generator-summary` имеют отдельные kinds/prefixes `ARR_MONO_ANCHOR`/`ARR_MONO_SUMMARY`, clock_source=`k6_go_monotonic_spike_v1`, epoch ID, Go version/module и source ns. Никаких mono values в *_unix_ms. Custom summary не публикует фиктивный k6_version2.3.0; фактический CLI version/SDK commit/binary SHA сохраняются в descriptor. Legacy DTO/decoder не переинтерпретируются.
- HTTP/work identity/counters/error classification используются через общий workload executor и event assembler. Разные entrypoints выбирают только clock/anchor/summary adapter. SDK import отсутствует в stock import graph.
- Direct parser требует единственный marker до client events, единственный terminal summary, matching run/epoch/source и закрытые counts. Сохраняются source context и raw; missing/malformed/foreign events не success. Main Go producer, не знающий нового marker, по-прежнему отвергает его.

## Влияние и риски

Затронуты load/core+workload и новый mono entrypoint/pure helpers, два новых schema файла, direct adapter, focused JS/Python/Go/native/Docker checks и clock docs. Main binding/relay/source seal — следующий отдельный integration step, не готовый capability. Runtime image остаётся pinned, executable подключается read-only явным override; source identity не выводится из image tag. Default config/locks не заменяются.

Bridge имеет overhead, общий для методов нового path: его ещё измерить E10. Native HTTP interval остаётся исходным wall-based Response.timings.duration, missing/negative сохраняются null+reason; не заменять его full-call. Storage ns/min positive read не precision bound. ±1ms protocol sensitivity сохраняется как консервативная проверка; новые данные не смешиваются с historical Date.now как один source. Main H1 alignment/H2 precision и source/resource gates остаются false/unknown.

## Проверка и порядок реализации

1. Timestamp-to-offset factories с одним outcome assembler; hand vectors legacy/mono equality, sub-ms, safe bounds/backwards/alias и HTTP mismatch negatives.
2. Strict new marker/summary fixtures, identity/order/epoch/unknown/missing/ns negatives. Shared executor: stock source не импортирует SDK, private host binding в mono запрещён до arrivals.
3. Direct descriptor/ELF/hash/ownership checks до mutations; mount/source recheck и failure raw/cleanup. Одинаковые HTTP headers/deadline/redirect0/одна attempt для clock sources.
4. Stock pinned-k6 selftests/HTTP suite и producer phase/clock tests; actual SDK direct probe, original failed predecessors сохраняются. Затем bounded fast3000rps/512VU/quota4 repeat с новым зарегистрированным source; не считать success одного probe final headroom/C_ref/pilot.
5. Обновить source/clock definitions, handoff/tasks/evidence. Дальше общий monotonic binding/runner/provenance до main; основная серия требует freeze и отдельного бюджета.
