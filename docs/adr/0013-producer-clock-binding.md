# ADR 0013 — фактический origin k6 и причинные clock probes

10.10.2026. Принято для следующего ограниченного milestone T14. Scoped plan по senior-architect; HTTP/public routing v1 и формулы protocol2 не меняются.

## Проблема и выбранный подход

Container launch, получение stdout и StartedAt реплики не являются началом measurement. Один scenario k6 включает warmup и measurement; его фактический origin — `exec.scenario.startTime` в Unix milliseconds. Это подтверждают [документация](https://grafana.com/docs/k6/latest/javascript-api/k6-execution/) и закреплённый [execution.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/internal/js/modules/k6/execution/execution.go). Producer Date.now и Go monotonic на Windows/Docker VM нельзя считать одним clock domain.

Выбраны три однократных HTTP probes в k6 setup до arrivals, затем один `ARR_ANCHOR` console record в iterationInTest=0 до первого data attempt. Варианты: passive stdout origin сохраняет источник, но не связывает часы; отдельный постоянный time service добавляет ненужный компонент; ограниченный handler в существующем host runner даёт проверяемые причинные интервалы. Probes не идут в router/replica, policy их не видит. Дополнительные http_reqs отделяются от arr_started/arr_terminal; они не входят в workload accounting. Marker logging до full-call interval; его observer effect остаётся E10.

## Контракты и состояние

`internal/experiment.ProducerClock` реализует http.Handler на `/clock/v1/probe`. Owner создаёт один экземпляр для fresh run и host launch time с monotonic component. Только POST JSON≤4KiB, exact schema/run/ids p0,p1,p2, каждый ID один раз; bounded ledger3. Ack echo schema/protocol/run/probe/sent_ms; server сохраняет h2 на входе handler и h3 до записи response. Никаких UTC server fields в расчёте. Owner запускает private listener с header/read/write timeouts, ограниченной сетью стенда и закрывает его после Bind; сам handler не открывает порты и не управляет Docker. Network ownership/authentication при общем run/collect обязательны, этот handler не является публичным сервисом.

Опциональный `ARR_CLOCK_ENDPOINT` — полный plain HTTP URL handler. В setup producer делает p1=Date.now, POST, p4=Date.now, exact ACK validation; три последовательных probes, без retries. Ошибка отменяет запуск до workload. Без endpoint marker всё равно сохраняется, но probes пусты и Bind запрещён. Не выводить clock endpoint в raw/manifest с credentials; URL validation запрещает credentials/query/fragment.

`producer-anchor` schema1/protocol2 содержит kind, run_id, scenario=work, iteration_index=0, scenario_start_unix_ms P, observed_unix_ms, clock_probes[{probe_id,sent_unix_ms,received_unix_ms}]. Strict validation требует safe integer ns differences, ordered probes и последний p4≤P≤observed. В Go Bind дополнительно сверяет каждый p1 с owned ledger. Marker receipt служит только проверкой доступности, не t0. Bind один раз; любые missing/mismatch/replay/bounds ошибки отклоняют привязку, без fallback к launch.

## Модель и ограничения точности

При условии постоянного clock offset, единичной скорости и отсутствии wall steps причинность даёт для каждого probe host origin интервал:

`L = h3 + (P − p4)·1ms − 2ms`, `U = h2 + (P − p1)·1ms + 2ms`.

2ms — консервативный запас quantization source timestamps, не доказанный absolute error bound. Пересечение трёх интервалов строится только через Go monotonic Add/Sub; оно также ограничено launch/receipt и причинностью marker observation: U≤receipt−(observed−P)·1ms+2ms. Пустое пересечение — alignment error. Midpoint используется как estimated host scenario origin; measurement origin получается Add(warmup). Caller ждёт этот origin до Controller.RunEvents. Host UTC в output диагностический. `conditional_interval_width_ns` показывает ширину **условного** интервала, не accuracy. Host receipt/launch, все h2/h3 offsets и source timestamps сохраняются раздельно для offline recomputation по producer-binding schema.

Clock drift/steps между setup, scenario start и дальнейшими запросами не ограничены этими probes. Поэтому returned TimeAnchor.Uncertainty=nil, raw clock_error_bound_ns=null, h1_eligible=false/h2_eligible=false. Нельзя подменять null половиной RTT/conditional width. Даже узкий probe interval не закрывает H1≤10ms или H2 native gate; T16 должен установить independent clock evidence и длительность его применимости. Bind не принимает произвольный пользовательский «доказанный» bound.

## План реализации и проверки

1. Strict producer-anchor schema и JS pure helpers; fixed timestamp/unsafe/backward/identity tests.
2. Bounded Go handler, immutable ledger, one-shot Bind и conditional projection; real httptest, replay/unknown/duplicate/null/case/UTF8/size/wall-step/monotonic/concurrency negatives.
3. k6 setup/first iteration integration. Opt-in native pinned k6 Go test: настоящий producer→host probes→ARR_ANCHOR→Bind, work counters и accepted requests совпадают. Подтверждает protocol, не clock accuracy.
4. Go/Python schema fixtures и CI; update interfaces/tasks/handoff/status/evidence. T14 остаётся In Progress: boot correlation/O08, owned listener/stream ingestion, warmup barriers, active faults, resources, collection/repeats/interrupt и T15 seal ещё обязательны.
