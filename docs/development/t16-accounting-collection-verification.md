# T16/T17: accounting collection → V08

30.10.2026. Реализация [ADR0066](../adr/0066-accounting-collection-and-v08.md), продолжение [lean harness](t16-lean-accounting-verification.md). Code `6dec486dfae8b8fe78ee0f79036bb53f8e103673`, исправление отображения `627ab71`. Production Go/HTTP/API и формулы не менялись.

## Поведение и запуск

`python -m scripts.e10_benchmarks --family accounting` по умолчанию печатает план, не запускает Go. Отдельные accounting plan/execution/inventory/verification kinds защищают границу G3. Job хранит policy=p2c_lif и control=full|lean, не новую production policy. Каждая пара N/C соседняя внутри блока; её первый control чередуется между блоками. Formal dry plan содержит120samples, balanced5/5 full-first/lean-first для каждой cell; это prospective дополнительный бюджет, не выполненная серия.

`--execute` использует прежние source/toolchain/affinity/stream limits, immutable manifest/SHA и no-replace publication. Functional:12cells/1x; pilot:1–3blocks/1–60s; measurement:10blocks. Measured modes требуют readiness и clean committed source. На этом ПК нужен explicit `--publication-python` к Windows Python, поскольку Linux no-replace на /mnt/c ранее не поддерживался. Никакого unsafe rename fallback.

`analysis overheads` принимает обычный raw-only descriptor с accounting root. Reader повторно проверяет raw stdout, семантику плана и manifest; не доверяет cached metrics. Series key разделяет family/mode/host/source/resources. Pair ID содержит collection:block:N:C; process_id — логический ID sample, **не OS PID**. V08 отдельно показывает full/lean individual points и missing coverage, без means/CI/H5. Functional label NOT PERFORMANCE ESTIMATE обязателен независимо от data-label. Стоимость исключённого пути включает node validation/oldest-age diagnostics и allocation/GC effects; это не изолированная цена операций со списком.

## Проверки

- RED: несуществующие family/parser и отсутствующие pair/coverage semantics; затем GREEN. Windows focused64tests PASS, Linux9non-renderer PASS. Full Windows Python suite **482tests/3skips/exit0 (170.555s)** до последующего axis fix. Synthetic fixtures не являются измерениями.
- Проверены deterministic/balanced120jobs, strict kinds/order/types, exact stdout/units/framing, cross-family rejection, no-overwrite, failure/11not-started slots, readiness/dirty source и forged cached result/inventory после reseal, pair IDs/mixed coverage/labels. G3 formal plan canonical SHA256 прежний: `54f823270380917878665c2f0563aa8c1ff5b4defbe2fcd5f6e5fbe2722b03c4`.
- Retained G3 raw повторно прочитан Win/Linux: collection276c7b42…, series9f98b9cb…, DTO SHA256 `f1ccc0ef4fc26a63ed9aeef1b25924db2420828ee2088fc3b60fe6e574d82669` совпали с прежним checkpoint. Старый raw не менялся.
- На визуальной проверке первого accounting export выявлено обрезание верхних markers при близких controls: range-based autoscale после нулевой нижней границы оставлял слишком малый запас. Regression RED воспроизвёл ylim100.05 при max100; renderer теперь резервирует8% от абсолютного max. После исправления **21focused tests PASS**, оба окончательных PNG просмотрены; full suite после этого локального renderer fix не повторялась. Первые figures сохранены как storage-valid, visual issue; не перезаписаны.
- Go harness уже проверен full tests/race/vet/build/consumer в родительской задаче; в этой Python-задаче эти broad checks не запускались повторно. Local WSL Matplotlib отсутствует: Linux renderer не объявлен проверенным.

## Реальный functional CLI

На clean source6dec486 выполнен один functional_smoke group:12отдельных Go invocations, ровно1iteration/cell, seed91001/RoutingSeed1001/GOMAXPROCS4/CPUs0–3. Все commands/CLI exit0, completed12/quality_verified=true, affinity_restored=true, performance_sample=false. Это только исполнение и сохранение данных; ни pilot performance samples, ни HTTP workloads не создавались. ПК измерительной нагрузкой не занят.

Raw: `experiment-data/overhead/e10_accounting_smoke_20261030`,35files; manifest SHA256 `628575b5967616fba0b72e843de923d90e769e563e12f7a274efaed27ab6e65b`, report `26b1cc48e64b15e5b958cdf20d5f9c90e3fbcf1be5c60de978121b70fc9a4e55`. Независимый read-only запуск verifier/reader на Windows и Linux дал одинаковые12rows/6pairs, collection `4e9c1d5c70d0aed584b04b5abd19619e0529f5210a23b5d51eaf1b6a39ba23eb`, series `f16f3f7482cd0144e9f2dc6ab273f323539debe047c5359d1ac36f5a32b332ad`, DTO SHA256 `0f765086c764d55159b7e8c4fdf4bdcd9c267cbb62c1e85fef1eec306a6c8dda`.

Штатные4CLI stages завершены exit0: `experiment-data/analysis/v08-accounting-20261030`; первый figures root `v08-accounting-figures-20261030` сохранён. После axis fix только figures/verify-figures повторены в **новый** `experiment-data/analysis/v08-accounting-figures-final-20261030`:586544bytes, catalog SHA256 `8988de525d72c56f497612070798206a367d9bb4891a966679b859365ffffa40`. Два PNG/SVG, CSV и14table rows:12functional samples и2missing-section rows. Accounting-only descriptor честно отмечает G3 microbenchmark unavailable в этой конкретной analysis; его отдельные прежние артефакты существуют. Mixed-family fixture показывает оба покрытия, без объединения series.

Локальная retention: `experiment-data/functional/e10-accounting-verification-20261030`; общий catalog `experiment-data/manifests/t16-accounting-20261030.json`: **87files/1428546bytes**, SHA256 `062c29a9f527b9f01e206ca976d5a70a4e7c88a14812d78b19c9fba84e178a7b`. Все entries повторно rehashed; initial/final figures, raw, analysis, source copies, test logs/negative diagnostics и recipes сохранены. Это local evidence, independent backup=false, не main execution receipt.

## Остаток до приёмки

Accounting collection/reader/renderer реализованы и functional path проверен. Performance120samples, fast HTTP on/off60runs, CPU precision/source/resource qualification, H5 и complete eligibility/reproduction ещё не выполнены. Следующая независимая инженерная задача — fast HTTP fixture/collector с явными observer on/off semantics и accepted/terminal/success CPU denominators. Не повторять готовые12smoke cells ради новых графиков.

T16/T17 и AC09–AC12 открыты. C_ref=null, H2 absolute precision UNKNOWN, independent backup=false. Hosted CI родителей PR45–47 account billing/spending-blocked; локальные PASS не заменяют exact-head hosted CI и не разрешают merge.
