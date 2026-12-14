# ADR0064 — standalone E10 raw → V08

28.10.2026, scoped plan по senior-architect. Зависит от collector PR45, не меняет public Go/HTTP/main raw contracts. Цель — дать штатному анализу читать E10 raw и строить V08; научная приёмка E10/T17 отдельно.

## Решение и данные

Новый `analysis/overhead_inputs.py` вызывает existing read-only verify_collection: exact stdout parser, manifest/units/identity/exit/resource metadata checks сохраняются. Flat inventory до/после и перед publication защищает от поздней подмены. Inputs только raw roots, без cached summaries: CLI `analysis overheads --inputs ... --output ...`, descriptor `{"overheads":[{"root":"..."}]}`. Не более16roots,512files/32MiB на root,256MiB суммарно; output использует общий immutable analysis.json/inputs.json/checksums publisher. Пересечение raw/output, duplicate roots или byte-identical copies отвергаются.

Новый kind `observed_overhead_calculation`, scope `descriptive_overhead`; H1/H2/H3/H5/source/precision/overhead/science qualification false. Storage verifier принимает этот явный kind и остаётся storage-only; старые primary/calibration/figure artifacts читаются без reseal. Исходные benchmark plan/env/stdout/stderr неизменны.

Collection identity — SHA256 полного inventory; sample и block IDs namespaced этой identity. Сопоставимый series key учитывает mode, benchtime, RoutingSeed, наблюдённые host/toolchain/source hashes, affinity/GOMAXPROCS; N/C/policy/repeat/order seed не превращаются в разные curves. Нет средних/CI/отношений H5 в этом adapter. При отсутствующем grouping context группа уникальна для collection и отмечена unknown, а не объединяется с другими. Failed/not-started rows сохраняются с null metrics/reasons, missing CPU не становится0. Functional smoke и pilot не смешиваются с formal mode.

## V08 и граница покрытия

Все planned samples остаются отдельными table rows. Microbenchmark panels: N против ns/op, process CPU ns/op, B/op, allocs/op, Pick wait ns/op; concurrency и controlled series разделены, без усреднения и CI. Mode, n processes и raw/config/source references обязательны. Functional smoke получает автоматический NOT PERFORMANCE ESTIMATE в заголовке независимо от data-label. Process CPU включает runtime/GC/harness, Pick wait не включает Complete wait; это не HTTP latency/CPU per accepted HTTP request.

Fast HTTP и lean reference пока не собирались: явные unavailable rows/coverage с причинами, без0/пустой картинки. V08 status rendered означает только microbenchmark coverage, не завершение полного E10. Primary/calibration artifacts без E10 получают V08 unavailable/no_source_rows. Старый catalog not_implemented остаётся читаемым. Общий SUPPORTED включает V08, scientific eligibility не повышается.

## Модули, риски, проверка

Затрагиваются overhead_inputs, artifacts, CLI, figure_data/figures и focused tests; общий publisher/renderer переиспользуются. Риски — смешение процессов/режимов/hosts, выдача smoke за performance, поздняя подмена и ложная completeness. Namespaced IDs/strict grouping/mandatory labels/late guards/coverage ограничивают их. Большие HTTP calibration trees не пересчитывать ради этой функции.

Порядок: known fixtures/negative RED tests → reader/kind/CLI → V08 table/renderer → focused+full Python regression → actual retained functional root normal CLI/verify/render/PNG review и hashes → docs/Issue17/stacked PR. Новых Go/HTTP/performance measurements не требуется. T17 остаётся открытым до fast HTTP/lean, complete eligibility и clean independent reproduction; H5 требует отдельных performance blocks/controls/precision/source/resource evidence.
