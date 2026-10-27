# ADR0063 — воспроизводимый V01 из component raw и primary calculations

27.10.2026. Принято, scoped plan по senior-architect. Требование — V01 в T17: offered rate против successful goodput/full-call success p99/errors, direct и router раздельно. Временные T16 exports не считаются штатным adapter. Public routing/HTTP/raw schemas и научные endpoints не меняются.

## Контракты и границы

Новый `python -m analysis calibrations --inputs descriptors.json --output fresh-directory` принимает только `{"calibrations":[{"root":"path"},...]}`:1–32closed auxiliary calibration trees. Paths относительны descriptor file. Cached reports/графики/approval booleans не являются inputs. Offline path не вызывает Docker/HTTP и не требует доступности старого SDK executable по исходному абсолютному пути.

`analysis.calibration_inputs` переиспользует source_file/stream_hash/RunReader, monotonic_direct.parse_stream, direct_summary/equal_summary и existing schemas. Требуются closed file manifest/SHA, exact saved plan/inputs, raw producer/client equality, physical joins и fresh cohort calculation. Report metrics сравниваются с повторным расчётом, не копируются как доказательство. Пределы:32trees,66flatfiles/tree,1GiB/tree и4GiB total,1million aggregate physical lines/tree и200kclient events/tree; large stdout128MiB. Sources/raw inventories проверяются повторно перед публикацией. Root без execution receipt не получает выдуманный receipt; общий retention inventory не ослабляется.

Failed/aborted report с целым inventory остаётся unavailable row; observed but quality-invalid также не превращается в plotted capacity point. Corrupt/missing/hash-conflicting input отвергает publication. Legacy wall-clock-only observations сохраняются unavailable с причиной, поскольку их пригодность к calibration не подтверждена; не исправлять исторические интервалы. Mono elapsed-format/source claims не становятся accuracy/source proof. Source/precision/headroom/resource/main warmup/C_ref qualification остаются false/null.

Выход использует существующие analysis.json/inputs.json/checksums.sha256 и общий immutable publisher. Новый kind `observed_calibration_calculation`, scope descriptive_calibration; все H1/H2/H3/science flags false. `verify_analysis` принимает оба явно ограниченных kinds и остаётся storage-only. Primary batch API/headers/options сохраняются; никаких synthetic primary batches для component-only input.

V01 получает direct rows из нового kind, router rows — из existing fresh primary batch calculations с известной router endpoint role и constant healthy deterministic measurement profile. Сложные/ramp/fault/unattested endpoint profiles явно unavailable, не подменяются average/warmup rate. Metrics относятся к measurement send cohort с сохранёнными поздними terminal completions. Все runs остаются отдельными точками, p99 не усредняется, CI/capacity onset/C_ref не выводятся.

Series identity сохраняет path/target, workload, requested resources, timing/connection phase, observed environment/images/clock source, кроме offered rate и seed. Для primary series сохранять batch identity и весь config, кроме rate/seed; неизвестная machine identity не разрешает pooling разных batches. Разные timing/resource profiles не объединять. Captured/requested settings не означают полный resource enforcement.

## Затронутые модули

- calibration_inputs: bounded offline reader/summary/late guard; без новой платформы исполнения.
- artifacts: shared two-file staging/publication helper и отдельный publish_calibrations; старые callbacks/final guards остаются перед rename после fsync.
- figure_data/figures: V01 table+three-panel markers, caption/context metadata, общий renderer/pins/font/CSV/SVG/PNG/storage verifier; V08 остаётся not_implemented.
- __main__: strict descriptor loader/subcommand; существующие analyze/figures/verify сохраняются.
- tests: known arithmetic, plan/producer/client/physical/manifest/identity negatives, invalid/legacy/null rows, resource/timing grouping, mutation/overlap/budgets/no-overwrite, byte-repeat exports и old primary regressions.

## Проверка и принятие

Сначала focused contracts → реализация reader/publisher/V01 → общий Python suite → fresh actual retained mono calibration replay и штатные figures/verify → PNG inspection/source/raw guards → CI/review/docs/Issue17. Новый HTTP workload не нужен. Shared framework regression gates обязательны, но повторять готовые T18 нагрузки не требуется. Для actual replay можно использовать сниженный OS priority: время offline анализа не performance result.

Риски — чтение больших raw и смешение несовместимых curves. Пределы/один текущий raw tree в памяти/strict grouping/no interpolation и false scientific flags ограничивают их. V01 implementation не закрывает T17: V08, complete eligibility и clean independent reproduction остаются обязательны. Router coverage проверяется отдельно по primary pipeline, component-only rows не притворяются router measurements.
