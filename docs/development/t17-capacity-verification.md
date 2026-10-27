# T17 V01 — штатная аналитика capacity observations

28.10.2026. Реализация по [ADR0063](../adr/0063-capacity-analysis-adapter.md): `analysis calibrations` читает auxiliary raw trees, общий publisher сохраняет fresh calculation/provenance/checksums, V01 строит goodput/successful full-call p99/errors против offered measurement rate. Это описательные наблюдения, не квалифицированная capacity. T17 остаётся In Progress: V08, complete eligibility и clean independent reproduction ещё нужны.

## Проверяемые свойства

- Mono producer/client equality, work identity/class, exact saved schedule, global P/A/C/D, physical joins и fresh measurement cohort. Saved report metrics должны совпадать с повторным расчётом.
- Flat manifest/SHA, bounded files/bytes/records, immutable fresh output, повторная проверка raw и analyzer sources после staging/fsync. Для auxiliary input не создаётся фиктивный execution receipt.
- Failed/legacy/quality-invalid rows остаются с причиной. Нет pooled p99/CI, интерполяции onset или назначения C_ref; source/precision/resource/science flags false.
- Direct single/equal и router разделены. Primary router допускается только с известным endpoint и постоянным здоровым deterministic measurement profile. Resource/timing/host/SDK differences разделяют series; seed/offered rate не разделяют. Порядок Docker snapshot records не определяет series.
- CLI relative descriptors, old batch CLI и shared storage/figure guards сохраняются. `verify`/`verify-figures` подтверждают storage integrity, не scientific eligibility.

## Инженерные проверки

18focused Python tests PASS после исправления обнаруженного CLI shadowing: loader больше не использует одну переменную для имени верхнего списка и вложенного evidence key. Проверены single/equal arithmetic, unavailable rows, tampering/hash/plan/producer/physical/identity negatives, byte/record/output budgets, overlap/duplicates, late mutation, synthetic V01 export и router role. Все synthetic examples явно маркированы, это не результаты измерений.

425full Python tests PASS/3Windows skips; после добавленных проверок26focused shared reader/artifacts/primary+secondary figures PASS, затем15reader/renderer PASS после visible title и8final PASS после axis-padding correction/regression test. При визуальном просмотре первой PNG замечен недостаточный верхний отступ goodput/offered reference: исправлен явным учётом всех plotted values и reference; v1 сохранён, v2 PNG просмотрен, подписи/markers читаемы. Новые HTTP loads не запускались. Raw находятся в local ignored experiment-data; independent backup=false.

## Реальные сохранённые данные

Descriptor `experiment-data/analysis/v01-inputs-20261028.json` указывает на два raw directories `calibration_direct_9ef330ea160d` и `calibration_direct_103ffa6f0943`. Fresh normal CLI replay завершён, все producer/client/physical/calculated-report comparisons и late raw/source guards PASS. Analysis `experiment-data/analysis/v01-staged-20261028`, analysis SHA256 `11f72a8d787ee387641eb31af78f6248bea3cdccef16070e55baf1b71b6e5b80`; storage18,092bytes. Figures `experiment-data/analysis/v01-staged-figures-v2-20261028`,247,934bytes; catalog SHA256 `d6f61f13b2a236670d074dbaa55a55398ccc66eb26dbf0610934b8020b5acfea`. Оба штатных verify commands PASS/storage-only. Анализ записан до последней правки presentation padding/title, figure catalog отдельно фиксирует фактически использованный renderer; raw/cohort calculations не менялись.

V01 CSV:1500rps→45,000success/0errors,goodput1500,p99full33.611134ms;1550→46,011success/489errors,goodput1533.7,p99full179.633705ms. Global P=A=C301,500/D0, global counts не выданы за measurement planned sends. Оба runs попали в одну controlled series после нормализации порядка Docker snapshots; разные timing/resource/host profiles не объединяются. Это те же завершённые T16 observations, не новые измерения: n1/rate, C_ref=null, H1/H2/H3/source/precision/resource eligibility не повышены. V08 остаётся not_implemented в catalog.

Local catalog `experiment-data/manifests/t17-v01-20261028.json`:15files/269,652bytes, SHA256 `623c8520bd49487e3da722e8fd3a32a189a138e5a533b643bfb2959657553b1b`, все entries повторно rehashed. Recipe/test logs/SHA256SUMS в `experiment-data/analysis/v01-verification-20261028`; raw не дублируются, предыдущий T16 raw catalog указан ссылкой. Исторический v1 viewport export сохранён отдельно и не выдан за final v2. Никакого внешнего backup не создавалось.

## Отдельное наблюдение CI main

Первый attempt CI40579476374 на docs-only main b7c88c4: Go/schema SUCCESS, container-functional FAIL в `TestRunComposeLive` при `compose start grafana`, `context deadline exceeded`. Code diff относительно ранее прошедшего06d57da содержит только7Markdown files. Логи не показывают, на какой из Docker start/inspect boundaries истёк5s budget; artifacts job не сохранил. Источник задержки не установлен. Production timeouts не увеличены, failure не скрыт. Повторён только failed hosted job: attempt2 завершён SUCCESS, весь run all3SUCCESS на том же b7c88c4. Это не доказывает исправление или причину исходного сбоя; ошибка в этом повторе не воспроизвелась. Это не локальная нагрузка и не основание менять результаты двух прошедших independent raw audits. Exact-head CI PR41 проверяется отдельно.
