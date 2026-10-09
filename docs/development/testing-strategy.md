# Стратегия тестирования

## Уровни

1. Contract/schema: valid/invalid configs, единицы, ошибки API, serialization round-trip.
2. Unit with fake monotonic clock/RNG: formulas, ties, no healthy, update eligibility, decay, age и epoch.
3. Concurrent lifecycle: Select+Reserve атомарны; arbitrary completion/cancel order; double completion обнаруживается; race detector.
4. Replica integration: bounded workers/FIFO, full queue, cancellation queued/running, state capture и admin idempotency.
5. HTTP integration: reused connection failure, timeout, partial body, reset, wrong body, client disconnect; физический attempt counter.
6. Runner/artifact: failed prepare/inject/drain, interrupted runs, checksum corruption, missing/doubled events, cleanup isolation.
7. Analysis: small hand-calculated quantiles/cohorts/CI blocks, all-errors, censored adaptation, units, determinism.
8. Short end-to-end correctness runs для A01–A07, затем scientific measurements по отдельному protocol.

## Существенные инварианты

- Reservation не теряется на любом пути возврата; n_i никогда не отрицателен.
- Старый epoch освобождает token, но не обучает новую оценку.
- P2C samples различны, при N=2 сравниваются оба.
- Probe/admin traffic не изменяет data counters и RTT estimates.
- Snapshot/metrics не изменяет state, PRNG или выбор.
- При DAE β=0 age не влияет; при равных τ оценки совпадают.
- Fast 5xx не получает маленький latency score; client cancel не штрафует replica estimator.
- Политика не получает work_class, истинную queue, multiplier или future timeline.
- После drain все очередь/слоты/reservations освобождены; оставшаяся серверная работа видна как дефект.

## Проверки, которые не должны быть flaky

RNG тестировать фиксированными sequences и boundary cases. Измерения nanoseconds/op в shared CI не использовать как hard gate; scientific overhead измеряется на закреплённом host. Тесты formula обновлений используют fake time и explicit tolerances. Ожидание goroutines синхронизировать событиями, не произвольными sleeps.

## Аналитические fixtures

Fixtures могут содержать искусственные маленькие arrays, предназначенные только для проверки расчёта. Хранить их в tests/fixtures и явно маркировать `synthetic_test_fixture`; не включать в research results, README performance tables или bibliography claims. Реальные datasets проверяются отдельно.

## Проверка изменения

Каждая задача: focused tests + затронутые integration checks. Изменение общего lifecycle/health/estimator требует полного policy contract suite и race. Перед protocol freeze — полный correctness gate. После успешных проверок не повторять broad suite без изменения/ошибки. Любое изменение semantics после main data требует нового experiment ID и повторения затронутой серии.

## Обязательные checks после аудита

- Public consumer вне module импортирует routing; foreign/duplicate lease, invalid Outcome, ErrClock cleanup, Close timeout/drain и late completion не ломают ownership.
- Peak: обе source files R06, zero/cold penalty, no floor10ms, immediate peak, state-mutating decision read, read-only Snapshot, одинаковый timestamp пары и ε branch.
- DAE/no_age config diff разрешает только β/variant; near-simultaneous completion order, long job при свободных workers, low-rate stale recovery. Hypothetical trace не меняет actual RNG/state.
- Analytics: H1 5s/no_age, H2 native/no_age, H3 60s/Peak; ±1ms SLO и δ_native ratio sensitivities, denominator≤0, missing native, class-specific E11 floor.
- Runner: S1–S7 counts468/738 и duration arithmetic; shared variant order, reused comparator без повторного счёта; E10/T25/pilot отдельно. Gate tests не являются проведёнными исследованиями.
