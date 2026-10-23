# ADR0052 — причинная привязка monotonic producer к runner

Принято23.10.2026 для реализации после ADR0051. Scoped plan по senior-architect; public routing/HTTP work v1 и protocol2 hypotheses не меняются. Это ещё не утверждение о готовом main backend.

## Решение и границы

Повторно использовать owned private clock/relay lifecycle и три однократных setup exchanges. Producer использует один SDK process epoch, integer ns и actual scenario StartTime. UTC/Date.now не участвуют в расчёте. Default legacy clock/DTO/parser остаются прежними; новый режим выбирается явно и несовместимые сообщения отклоняет. Новая привязка не разрешает main автоматически.

Первый атомарный шаг — host clock ledger/Bind и независимая Python-проверка его результата. Следующие шаги: JS bound-source entrypoint, incremental Go stream/phase callbacks, private relay/forwarder, native/owned Compose options и artifact/source/runtime verifiers. Не выдавать готовый ledger за выполненную интеграцию всех этих слоёв.

## Внутренние контракты

`NewMonotonicProducerClock(runID, launch)` создаёт тот же bounded `ProducerClock` в отдельном режиме. Legacy constructor/Bind допускают только legacy mode. Mono handler принимает только POST `/clock/v1/monotonic-probe`, JSON≤4KiB: schema_version1, protocol_version2, kind=`producer_monotonic_probe`, run_id, probe_id p0/p1/p2, clock_source=`k6_go_monotonic_spike_v1`, epoch_id32hex, sent_source_ns. ACK повторяет эти поля и acknowledged=true. Произвольный endpoint не становится публичным API; owner задаёт timeouts/auth/network isolation.

Ledger хранит host receive/send time.Time с monotonic component и original source ns/epoch. Последовательные p0–p2 без retry/replay/смены epoch; lock не охватывает HTTP IO. Source ns и host offsets — safe integers [0,2^53−1]. Missing monotonic component/unsafe/backwards clocks отвергаются, без clamp или fallback к launch. Same-mode Bind одноразовый и проверяет raw sent values против ledger.

Для main source вводится отдельный `producer_monotonic_bound_anchor`: поля direct anchor ADR0051 плюс clock_probes[{probe_id,sent_source_ns,received_source_ns}]. Direct DTO/kind не расширяется молча. Source schema/clock module/Go version/epoch, ordered nonoverlapping probes, последнее receive≤scenario_start_ns≤observed_ns обязательны. Отдельный `producer_monotonic_clock_binding` сохраняет source, host probes, UTC descriptive projections, host receipt offset, warmup, conditional lower/upper/width, nullable clock_error_bound_ns и false H1/H2 flags. Source monotonic values никогда не записываются в *_unix_ms.

## Условная модель

Все host values ниже — integer ns от owned launch. S — producer scenario origin, O — producer marker observation; s_i/r_i — producer send/receive; h2_i/h3_i — host receive/send. При условии постоянного clock offset и единичной относительной скорости:

`L=max(0, max_i(h3_i + S-r_i))`

`U=min(hostReceipt, hostReceipt-(O-S), min_i(h2_i + S-s_i))`.

Если L>U, binding invalid. Estimate=L+floor((U−L)/2); measurement anchor=launch+estimate+warmup, сохраняя host monotonic component. В новой модели нет legacy ±2ms quantization inflation: это integer-ns source. Это **не** нулевой error bound: неизвестные clock rate/drift/VM effects не оценены. clock_error_bound_ns=null, H1/H2=false до отдельной калибровки; conditional width нельзя выдавать за unconditional accuracy. UTC projections нужны для описания/сопоставления, расчёт использует monotonic offsets. Само сохранение ns не доказывает resolution.

## Риски, проверка и порядок

1. Go deterministic clocks: exact interval/midpoint/anchor; distinct mode/path; malformed/extra/null/duplicate fields; unsafe/epoch/order/replay/missing/contradictory probes; bind-once, cancellation-owner boundary и race. Начать с поведения тестов, затем реализация.
2. JSON schemas и Go-emitted fixtures; Python независимо пересчитывает ledger/source joins, interval/width/midpoint/UTC projection и false/null gates. Negative mutations проверяют смысл, не только SHA.
3. Actual localhost3exchanges+source marker → Go Bind → Python recomputation, без workload. Default stock clock fixtures остаются совместимыми.
4. Затем bound JS entrypoint и Go producer/phase/relay интеграция с raw+cleanup+source guards; actual owned HTTP run до matched pilot. Сохранять no inherited ARR overrides, request identity/deadline/одну attempt. ABI/public routing не меняются.
5. Обновить source/compiler/runtime/canonical readers до acceptance и зарегистрировать clock source до pilot/freeze. Historical raw прежнего source не переписывать. C_ref/headroom/precision/research readiness этим ADR не повышаются.

Открытые измерительные вопросы: absolute clock-rate/drift bound на текущем Windows/WSL host, native HTTP accuracy и observer overhead. Они не блокируют независимую реализацию host contract, но блокируют зависимые научные claims.
