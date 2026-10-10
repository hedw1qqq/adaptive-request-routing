# T10 — EWMA / Peak EWMA

10.10.2026: реализованы A05/A06, включая Peak/no_explore; APIv1 сохранён. DAE и Peak/with_age относятся к T11. Baseline core прошёл CI 38049061396; actual HTTP trace observer equivalence выполнена в [T12](t12-verification.md). Issue закрывается после hosted CI этой интеграции.

## Источник и семантика

Оба исходника прочитаны через GitHub API на commit `ca472deb355c7d3b8d7eb077223991e8c8f4ad8b`, операторы проверены в raw source. Тесты используют локальные literal fixtures и не зависят от сети.

| Файл Finagle | Git blob | SHA256 исходных bytes |
|---|---|---|
| [PeakEwma.scala](https://github.com/twitter/finagle/blob/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/loadbalancer/PeakEwma.scala) | e6d4d3975e03010d150ca4f944738362e1fb5317 | 9526266710fc5100f56fe60b2c07c2b304ee41769adb9d3c0394ee71ef3c0d78 |
| [Ema.scala](https://github.com/twitter/finagle/blob/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/util/Ema.scala) | 5cd076d43eb49d387ce1639df421f4896174e3e1 | 5b572b03f0283a512a86150806394e600142e2aef6248e64bebf1903e9cf885d |

Peak scalar имеет zero/uninitialized state, immediate peak reset, decision Observe(0), cold occupied penalty, underflow→cold rule. Get вызывается единожды на candidate, timestamp общий для decision; exploration не читает score. Snapshot копирует сохранённую cost, не projected value. Успешный Peak feedback без floor, по ADR0003. A05 — prior/floor и completion-only exponential update. Ошибки/queue_full получают общий penalty; отмены, not_sent, clock failure и old epoch не обучают.

Finagle service acquisition/close lifecycle не воспроизводится: наш feedback reservation→Complete, общий HTTP/health/penalty/exploration — явные адаптации. Никакого сравнения эффективности пока нет.

## Проверки

Первоначальные public tests FAIL на New с неинтегрированной policy; после реализации проходят. Source scalar fixtures: cold, 10 ms→3.6787944117144233 ms→2.6175939500232425 ms, same-time immediate 20 ms, zero sample, underflow; это вычисленные тестовые значения. Проверены m0/m1/pair, единый clock capture, uniform no-read, Snapshot state/RNG invariance, все terminal kinds, zero-duration floor distinction, epoch reset с live token, late feedback, clock failure cleanup и concurrent lifecycle.

Windows: `go test ./...`, `go vet ./...`, `go build ./...`. Linux: полный `go test -race ./...` и отдельный consumer race suite. CLI принимает публичные `p2c_ewma`/`p2c_peak_ewma`; canceled-startup tests проходят. Raw decision traces и observer invariance проверены в T12. Observation overhead, Compose/runner, calibration и научные результаты ещё не готовы.
