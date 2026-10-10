# Инженерный план по принятой архитектуре

09.10.2026, T01–T19. Основание: поручение на реализацию, ADR0001 и канонические protocol2/APIv1 документы. План не меняет исследовательскую постановку.

## Границы и критический путь

1. T01: inventory/unknown external conditions. T02: schemas v1, strict validation и toolchain lock. T03: Go module, consumer, pinned CI.
2. T06: `routing` — одна блокировка, instance-owned leases, linked pending list, O(1) healthy pool, epochs, Close/drain. Сеть и IO за границей библиотеки.
3. T04: `internal/replica` bounded FIFO, cancel removal, captured workload/state. T05: `internal/router` HTTP adapter, exactly one attempt, all-return-path Complete. CLI находятся в `cmd/replica`, `cmd/router`, `cmd/experiment`.
4. T07/T08: common health и RR/Random MVP. T09/T10/T11: queue-aware/latency policies/DAE с mathematical traces и негативными fixtures.
5. T12–T15/T17/T18: bounded observations, k6 timing, runner, artifacts и offline analysis fixtures, E2E correctness. T16: calibration и ограниченный pilot. T19: готовность freeze; бюджет main согласуется отдельно.

## Контракты и состояние

`routing` не импортирует transport, config loader или metrics. Public types/operations следуют public-api.md. `internal/contracts` владеет HTTP/admin DTO и strict JSON/YAML decoding; machine-readable schemas в `schemas/v1`. HTTP outcome → routing Outcome маппится только адаптером. Immutable payload artifacts сохраняются отдельно от Git; версии schema1/protocol2 различаются.

Lease содержит owner identity, reserve timestamp/epoch и узел двусвязного списка; завершённые leases не хранятся в глобальном registry. Старые epochs сохраняют pending/accounting до фактического Complete, но не обучают. Ошибка часов не скрывает освобождение. Close запрещает выдачу, ждёт drain вне lock.

## Риски и проверка

Deadlock/утечки → contract/race/stress tests, no network under lock. Hidden retries → POST без GetBody/idempotency key плюс физический upstream counter. FIFO/cancel race → явные state transitions и управляемые blocking workers в тестах. Clock/float units → conversion fixtures и отдельный precision gate, ns storage не доказательство точности. Shared host/observer effects → separate calibration, bounded logging, counted losses. Неизвестные требования кафедры не заполняются догадками.

## Checklist исполнения

- [x] T02 schemas и invalid fixtures покрывают keys/ranges/variants/intervals.
- [x] T03 сборка, CI, внешний consumer проверены.
- [x] T06 lifecycle/epochs/clock/Close/race приняты до HTTP.
- [x] T04/T05/T07/T08 functional MVP принят.
- [x] T09–T11 все policies/variants и математические traces проверены; T10 trace integration evidence — T12.
- [ ] T12–T18 raw/runner/analysis correctness и limited pilot приняты.
- [ ] T19 prerequisites, hardware/time/storage budget подготовлены; main отдельно разрешён автором.

## Уточнение T05 — HTTP adapter (10.10.2026)

`internal/router` принимает immutable endpoint map и внутренний Accounting adapter с теми же публичными Pick/Complete/Snapshot types; основной экземпляр — routing.Balancer. Это позволяет T07 сериализовать health transitions с Complete без второго policy API. Запрос валидируется и ограничивается 4096 bytes до Pick. Deadline стартует после validation; каждому успешному Pick соответствует deferred Complete до клиентской записи. NotSent применяется, если context уже завершён после reserve, но RoundTrip ещё не начался.

Один общий HTTP/1.1 Transport: без proxy/compression, MaxConnsPerHost ограничен admission cap, dial входит в общий deadline. Используется непосредственно RoundTrip: redirect не выполняется; POST body nonempty, GetBody=nil, нет idempotency header. Это запрещает transport replay; physical counters проверяются на reused connection/reset. Response body ограничен 32768 bytes, читается полностью до terminal/Complete. Success требует совпадения IDs и result: для delay — заданное число x; CPU — 16 lowercase hex, семантическая проверка checksum требует captured_multiplier и выполняется offline/генератором, policy этих данных не получает.

Внутренний terminal receipt для T07/T12 содержит Outcome, Completion, attempted и upstream elapsed, но не выдаёт выдуманные score/age diagnostics. Canonical router JSONL/decision counters добавляются в T12. CLI T05 использует явные flags и replica ID=URL; runner T14 разрешит общий YAML в эти настройки. Transport IO и callbacks вне library lock. Проверки: strict bodies, mismatched/oversized/truncated upstream, redirects, 5xx/queue_full, router deadline, client disconnect, overload/all-down, no-replay, not_sent, accounting drain.

## Уточнение T07 — сериализация health

`internal/health.Manager` — единственный writer SetAvailable в стенде; внешний владелец не меняет Balancer напрямую. Порядок lock: health→routing, обратного обращения нет. Pick/Complete/probe-result проходят health lock; network probes снаружи. Complete сначала всегда освобождает lease, затем использует Eligible+epoch для passive streak. Три independent active или passive failures дают DOWN; cooldown начинается по monotonic clock. До конца cooldown successful probes не копят recovery count; затем два подряд успешных probe дают UP. Client cancel/queue_full/NotSent не меняют streak.

Probe token принадлежит Manager, хранит epoch и потребляется один раз. Одновременно не более одного probe на replica. Late result освобождает probe slot, но старый epoch не изменяет streak; cancellation scheduler не считается failure. Bounded N workers/tickers, независимый health seed для initial phases. Health callbacks outside locks; snapshots owned/read-only. Library estimator reset по SetAvailable интегрируется с самими estimators в T10/T11, epoch/accounting уже реализованы в T06. CLI задаёт admin URL отдельно от dataplane; runner должен разрешить его из конфигурации стенда, без угадывания порта.

## Scoped plan T10/T11 — estimators

Затронуты routing/balancer.go, selection.go, новый estimators.go и formula/contract tests; CLI сохраняет публичные policy IDs. replicaState получает bounded scalar values/timestamps, без goroutines. Shared Pick передаёт единственный now в selection; Complete вычисляет eligible sample; UP reset сохраняет live pending. Snapshot заполняет уже определённые APIv1 fields чистой копией.

Риски: повторный Peak Get меняет baseline; floor на Peak меняет cold state; reset может скрыть live работу; age может попасть в no_age. Меры: один score на candidate, independent literal fixtures, epsilon=1 no-read fixture, m1/pair fixture, Snapshot RNG/state invariance, old-epoch completion и beta-only configuration diff. [ADR0003](../adr/0003-estimator-integration.md) уточняет success sample без изменения принятого A06.

Checklist: failing public tests → A05/A06 scalar + selection/feedback/reset → pinned-source trace tests/race → T10 evidence/Issue; затем failing DAE tests → dual values/age/variants → negative examples + common health recovery for all RTT policies → T11/T07 evidence/Issues. Обновить README/HANDOFF/PROJECT_STATUS фактически. T12 diagnostics остаётся отдельной задачей: текущий API не имеет callback/decision receipt, не добавлять скрыто такой контракт.

## Scoped plan T12 — observations

По [ADR0004](../adr/0004-immutable-decision-observations.md): routing получает immutable Lease.Decision и fixed candidate receipt; selection записывает уже рассчитанные scores, без повторного Peak read. Один RTT tie coin используется actual/counterfactual выбором; diagnostics не включаются условно в policy RNG. internal/router Terminal переносит receipt/timestamps; internal/observability владеет DTO/writers/Prometheus registry/trace sampling. cmd router/replica подключают bounded writers и admin metrics, завершают writer после accounting drain. Dashboards/provisioning — отдельные declarative files.

Риски: snapshot-after-Pick выдаёт неверный n_before; virtual tie меняет RNG; metrics labels растут; IO blocks hot path. Меры: capture under existing lock, fixed value copy, unconditional core tie coin, independent sampling, enum/replica-only labels, bounded async writer. Tests из ADR0004; failed observation makes run invalid, не HTTP-success автоматически failure. Config/runner switches observations разрешаются в T14 с отдельным E10 observer cost gate.
