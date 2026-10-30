# ADR0066 — accounting raw collection и V08

30.10.2026. Scoped plan по senior-architect, после ADR0065. Production Go/HTTP/API, protocol 2 и матрица G3 не меняются. Цель — довести готовый test-only full/lean harness до проверяемого raw → analysis → figures пути.

## План и данные

Расширить существующий `scripts/e10_benchmarks.py` явным `--family accounting` (default policy). Старые policy plan/report/inventory kinds, jobs и parser остаются прежними. Новый kind prefix `e10_accounting_`: plan/execution/inventory/verification, schema1/protocol2. Strict dispatch по kind: неизвестный family/extra keys/order отвергаются. Не добавлять full/lean в список production policies.

Accounting job: sample_id `e10acct_NNNN`, block, policy=p2c_lif, control=full|lean, N4/32/128, C1/64. В каждом block6пар N/C; порядок пар перемешан seed91001, два controls каждой пары соседние, первый control выбирается seed и чередуется между blocks. Formal10blocks дают5 full-first и5 lean-first на каждую cell,120separate-process samples; functional1block/1x, pilot1–3blocks/1–60s. Это дополнительный prospective microbenchmark budget, не согласование measured/main серии. Fresh readiness/clean committed source для measured modes обязательны.

Отдельный `parse_accounting_sample` принимает только anchored BenchmarkE10Accounting/full|lean/N/C; старый parse_sample accounting rows отвергает. Общие framing/units/CPU/platform/bounds checks повторно используются. Collector/verifier выбирают один parser по plan kind; cached result сверяется с exact raw stdout. Shared source/affinity/toolchain/retention/error/no-retry/native Windows publisher сохраняются. Старые immutable trees не переписываются.

## Анализ и визуализация

Обычный `analysis overheads` автоматически принимает проверенный kind через существующий descriptor raw roots. Accounting records получают явный benchmark_family=accounting; series hash включает family, policy records сохраняют прежнюю identity/grouping. Sample process/block IDs namespaced collection hash, дополнительный pair_id=collection:block:N:C объединяет только два controls одной cell. Unknown source context остаётся unique; mode/host/source/GOMAX/affinity не смешиваются.

V08 section lean_reference содержит отдельные full/lean process rows с CPU/elapsed/allocation/Pick-wait, control и pair_id. Рисовать отдельные панели accounting по series/C; G3 panels отдельно. Coverage различает microbenchmark, lean_reference и fast_http, явно сохраняет отсутствующие секции и failed/not-started slots. Functional label NOT PERFORMANCE ESTIMATE автоматический и независим от пользовательской подписи. Нет pooled means/CI, CPU ratio/H5 или scientific qualification. Fast HTTP остаётся unavailable.

## Риски и проверки

Затронуты collector, overhead_inputs, figure_data/figures и focused tests. Риски: relabelling controls как policies, неправильная pairing/order, смешение source/modes и ложная completeness. Strict kinds/parser, pair IDs, independent process IDs, family grouping и coverage guards ограничивают их. Сравнение всё ещё относится к полному исключённому tracking path, не изолированным pointer operations.

Порядок реализации: known synthetic parser/paired-plan RED tests → общий bounded collector/verifier → reader/table/renderer → failure/tamper/readiness/source/no-overwrite/mixed-family tests → Python regression → штатный четырёхэтапный CLI на synthetic fixture и retained policy raw без новой нагрузки → PNG inspection/immutable evidence/docs/Issues/draft PR. Functional accounting live 1x допускается только отдельной явно обозначенной проверкой, если действительно нужна для проверки CLI/harness; measured Go/HTTP runs сейчас не запускать. Hosted CI/merge gates остаются отдельными.
