# ADR 0005 — k6 generator boundaries

10.10.2026. Принято до реализации T13. Research protocol2 и HTTP/public APIv1 сохраняются.

## Контракты и выбор

Один локальный k6 process и один `ramping-arrival-rate` scenario на весь warmup+measurement. `scenario.iterationInTest` уникален в пределах этого scenario; work_index = index_offset + iterationInTest. Runner T14 строит один сценарий, не запускает отдельные scenario с совпадающими индексами. Index и ns offsets ограничены JS safe integer; uint64 workload seed передаётся десятичной строкой и вычисляется с BigInt. Stateless SplitMix64 совпадает с Go replica по seed/index, без policy/replica ID. Поддержка BigInt проверяется закреплённым k6 binary, не предполагается по Node.

Internal load plan — отдельный strict JSON artifact, не замена общего YAML config. Start rate и target stages явные: положительная duration линейно меняет rate, нулевая stage мгновенно устанавливает rate перед hold. Для E02 нужен ramp, для burst/periodic — zero-duration jump + hold. Canonical config разрешает runner, сохраняющий resolved load plan. Preallocated=max VUs, один POST на iteration, redirect0, никаких retries/sleep. Graceful stop >= client deadline.

Date.now непосредственно вокруг HTTP call сохраняет full-call ns, wall-clock source и 1ms quantization. При обратном ходе часов тест помечается failed, event с отрицательными/выдуманными zero spans не публикуется. Native Response.timings.duration сохраняется как original float ms и единожды округлённый ns; missing/negative/nonfinite — null+reason. Status/payload validation и logging вне HTTP timing. Success без native timing остаётся success, но precision/H2 gate не проходит. CPU success проверяет envelope/hex shape; captured_multiplier checksum offline остаётся T15.

Console raw имеет проверяемый префикс ARR_EVENT и JSON payload; оригинал log сохраняется. Summary содержит отдельные started/terminal counters и k6 iterations/drops, rounding-aware planned count. Reconciliation не приравнивает counter increment к физически принятому router request. Ingestion/backpressure/loss и phase reconciliation реализуются T14/T15.

## Проверенные источники и риск точности

k6 v2.3.0 commit `e0887846143ab176d4b5483c9d52cf3b3e009f1a`. Tracer использует `time.Now().UnixNano()` и subtraction Unix timestamps, а не гарантированно монотонный duration. Sobek Date.now использует runtime now→milliseconds. Storage ns/float не устанавливают абсолютную точность; измерительный bound пока неизвестен, H2 measurement-limited до T16. Source pointers и evidence сохраняются load/precision-report.md.

## Scoped implementation plan

Затронуты новые load/*.mjs (pure functions+thin k6 adapter), strict load-plan schema и fixtures/tests; Go routing/replica formulas не меняются. CI запускает pure JS tests через pinned k6 selftest, чтобы не вводить Node dependency в обязательный runtime. Internal DTO, sample identity и clock conversion тестируются до runtime. Риски: JS integer loss, BigInt incompatibility, per-scenario collisions, redirect/summary API drift, wall-clock regression, stdout bottleneck. Проверки: literal Go/JS class vectors, sub-ms rounding/null/clock fixtures, binary selftest, actual HTTP known counts/drop case, schema validation, hosted CI. Precision report явно оставляет absolute bound unverified.
