# T13 — arrivals и два client измерителя

## Дополнение по ревью 10.10.2026

До исправления negative k6 fixture классифицировала HTTP418/invalid_request как invalid_request вместо invalid_response. Теперь140 assertions проверяют literal HTTP v1 table: positive mappings, несовместимые статусы для каждого кода, неизвестный wire code и503/unavailable→upstream_failure. Реальная controlled HTTP418/queue_full fixture также даёт invalid_response. Все9 functional cases сохраняют physical request/terminal/counter reconciliation; новое ignored artifact root tmp/t13-synthetic_test_fixture-iw1anpqk. Native precision gate остаётся открытым P1 для T16/T19, не закрыт исправлением классификации.

Обнаружено, что k6 возвращает exit0 при обычной exception итерации selftest. CI теперь дополнительно требует marker ARR_SELFTEST N passed, который появляется только после всех assertions; один process exit0 не считается доказательством. Это защита самой проверки. Исторические47 assertions/8 cases ниже относятся к первоначальному T13 milestone.

10.10.2026. Реализованы load/core.mjs, thin k6 adapter, strict load-plan schema, functional checks и source report. [ADR0005](../adr/0005-k6-generator-boundaries.md), [precision report](../../load/precision-report.md).

## Проверки

Initial pure selftests FAIL на отсутствующем core module, затем 47 assertions проходят Node и pinned k6 v2.3.0 VM: BigInt, uint64 wrap, unique/safe indices, literal Go/JS class vectors, stage area/jumps/ramp, strict nested duplicate rejection, unknown keys, deadline/VU gates, native .1234567ms conversion, null/NaN/Inf, malformed responses, timeout, backward clock и summary counts.

Go TestGeneratorClassVectors независимо проверяет те же literal class values, включая uint64 max seed и safe integer max index. Новая схема и cross-field cases входят в Python suite (9 tests/20 schemas). Windows полный test/vet/build прошли; Linux replica race прошёл, public routing contract в T13 не меняется.

Linux k6 functional suite: success/invalid/queue/redirect/reset/deadline/VU exhaustion/stdout backpressure. Физические handler calls без duplicates совпадают с client terminals и counters; reset уже принятого POST не вызывает replay, redirect не вызывает GET. Dropped iterations сохранены отдельно. Functional-only WSL запуск не имел актуального jsonschema; все 201 сохранённых client events, 8 load plans и 8 summaries затем проверены strict validator в pinned Windows Python3.12.1. Root ignored tmp/t13-synthetic_test_fixture-0dp5i212; research_results=false. Эти counts проверяют транспорт/сохранность, не научный throughput.

CI использует проверенный k6 Linux archive SHA256 и выполняет те же runtime/selftests вместе со schema validation без skip. Commit559138b, hosted CI38052664739 success (Go и schemas+k6); Issue13 закрыт.

## Ограничения и следующий gate

Native source timing основан на Unix timestamps; absolute error bound и platform resolution не установлены. H2 пока measurement-limited; T16 калибрует chain по matched pilot references. k6 допускает zero-byte retry reused connection, поэтому один script POST не называется одним socket/dial attempt. CPU checksum с captured multiplier остаётся T15. T14 разрешит YAML, warmup/measurement barrier, scenario clock alignment, ingestion/backpressure accounting и Compose. Длительная серия не запускалась.
