# T12 — наблюдаемость и исходные события

10.10.2026. Реализованы bounded async router/trace/health JSONL, replica/router Prometheus endpoints, immutable decision receipts и диагностический dashboard. API receipt — e21b4c0; отдельное решение [ADR0004](../adr/0004-immutable-decision-observations.md). Состояние hosted CI записывается в PROJECT_STATUS и Issue после получения conclusion.

## Проверенная семантика

Receipt фиксируется до increment inflight, имеет owned values и не меняется после Complete. Trace использует уже вычисленные scores и тот же tie coin; sampling не потребляет policy RNG. Реальный HTTP integration test с управляемыми часами сравнивает 50 запросов при logging off/on для EWMA, Peak и DAE: IDs и полные estimator snapshots совпадают. Это закрывает локальную часть trace gate T10.

Known-count fixtures проверяют raw/trace counts, health events в отдельном stream, earliest disagreement по decision time при обратном порядке завершений. Reject без lease имеет explicit null для неизвестных spans. Failed Complete сохраняется как internal_error, invalidates run. Overflow и отказ записи считаются, Submit не ждёт диска, Close сообщает потерю. Метрики имеют ограниченные labels; scrape после прогрева Peak и idle не вызывает Get и не меняет estimator. Проверены физические replica counts и queue/service histograms.

## Выполненные проверки

- Windows: полный `go test ./...`, `go vet ./...`, `go build ./...`; внешний consumer проходит отдельно.
- WSL/Linux: полный `go test -race ./...` и отдельный consumer race suite. Зависимости получены из проверенного Go download cache через file GOPROXY при недоступности сетевого proxy; go.sum проверяется, GOSUMDB не отключён.
- Python schema suite: 8 tests, 19 schemas; actual DTO JSONL проверен strict validator.
- Linux functional process check: по два replica процесса и router для EWMA/Peak/DAE; восемь HTTP success на policy, metrics counts, DOWN→UP, SIGTERM/drain, exit0. Проверены 24 router events, 24 физических replica events, 24 pair traces и 6 health events по схемам. Артефакты: ignored `tmp/t12-runtime-synthetic_test_fixture-nullte38`, это synthetic_test_fixture, research_results=false.
- Dashboard: 11 panels, JSON/YAML structure validation; Go/process resources и availability имеют отдельные units.

## Ограничения

Grafana provisioning/import/rendering проверяет T14 при запуске Compose. Raw offsets пока process-local; общий barrier/timeline и artifact hashes — T14/T15. Instrumentation spans не доказывают clock precision и не заменяют клиентские измерители. Receipt/observer overhead измеряет E10. Никаких научных throughput, quantiles, adaptation или superiority results не получено.
