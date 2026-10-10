# ADR 0004 — immutable decision receipt

10.10.2026. Принято для реализации обязательной T12 до freeze/исследовательских данных. Public APIv1 получает совместимое дополнение; формулы, probabilities, hypotheses и HTTP/schema version не меняются.

## Проблема и выбор

После Pick невозможно восстановить n_before и score из Snapshot; повторный Get Peak меняет estimator. Callback под lock нарушал бы границу IO и создавал deadlock risk. Вместо этого Lease хранит bounded value receipt, доступный через `Decision() Decision`: sequence, replica/epoch, policy/variant, decision time, wait/compute durations, n/oldest age перед increment, score-known flag, reason и максимум два value candidates. Нет live pointers, callback или workload inputs. Receipt неизменяем после выдачи, включая concurrent Complete; external consumer проверяет контракт.

Для RTT pair selection один равномерный tie coin берётся **всегда**, до выбора actual/virtual winners, и используется обоими. Это уточнение порядка PRNG draws до freeze, а не изменение распределения P2C или формул. Default DAE/no_age используют один и тот же порядок. Diagnostics/logging on/off не меняют draws; виртуальное сравнение не берёт дополнительный coin. RR/Random/LIF/P2C-LIF сохраняют прежние rules. Адаптация distributor/RNG не объявляется Finagle semantics; закреплена только scalar metric.

DAE virtual contrast: default/single/no_explore против beta0; no_age против hypothetical beta=.5. AgeActive означает хотя бы одного candidate с age term выше latency base; для no_age это counterfactual activation. AgeChangesWinner сравнивает with/without age на той же паре/coin. Exploration и m1 исключаются. Hypothetical — diagnostic decision, не альтернативная trajectory или causal effect.

## Интеграция и ресурсы

Router terminal сохраняет receipt и local durations вне library lock; writer bounded/nonblocking, errors/drops считаются и вызывают nonzero exit. Router events и 1% pair traces пишутся в разные JSONL streams; sampling stateless hash(observation seed, sequence), не policy RNG. Health transitions остаются диагностикой и не попадают в workload raw stream. Prometheus registry на process; bounded replica/outcome labels, Go/process collectors; сбор Snapshot не обновляет Peak. Replica metrics используют уже доступный terminal event и pool Snapshot. Dashboard provisioning — artifact, запуск в Compose проверяется T14.

Library state растёт только на фиксированный receipt на каждый живой/retained lease и monotonic sequence counter; completed lease registry отсутствует. Timing использует system monotonic clock для overhead, не меняет injected decision Clock или formulas. Observer effect стоимости receipt/logging/metrics измеряется в E10; lean baseline отдельно. Переполнение sequence прекращает выдачу вместо повторного token ID.

Raw router outcome enum v1 дополняется `internal_error` для уже существующего HTTP/internal accounting error. Такой event сохраняется, но recorder invalid counter и nonzero exit запрещают считать run валидным; нельзя записать прежний success после failed Complete. Unknown/prevalidation requests остаются в client events. Terminal timestamp успешного Complete совпадает с decision.At+FeedbackDuration; decision_wait_ns измеряет только library mutex, не внешний health lock. Age counters поступают из terminal receipts; первый offset берётся по minimum decision time, а не порядку завершений.

Для measured DOWN/UP offsets добавлен отдельный additive health-event v1 (event_type=health_transition, run/replica/epoch/available/offset), без смешивания с workload JSONL. Callback Manager выполняет bounded enqueue вне locks. Ручной CLI включает файл через --health-file; experimental runner обязан сохранять его. Probe attempts не маскируются под data attempts; причина transition не выдумывается, если callback её не предоставляет.

Rejected Pick не выдаёт lease/receipt и не позволяет разделить wait/compute; router-event допускает null для этих двух spans при отсутствии reservation. Ноль не подставляется как вымышленная измеренная длительность. Перед freeze consumers должны учитывать nullable spans; reserved observations сохраняют integer ns. Это исправление незавершённого schema1 до первого dataset, без изменения алгоритма или primary endpoints.

## Validation и checklist

1. Failing receipt tests; immutable owned copies/after Complete/concurrent reads.
2. Single captured policy Clock; one Peak Get/candidate; same tie coin actual/virtual, beta0/threshold fixtures.
3. Logging/sample off/on: identical selected IDs/estimator states/RNG sequence на одинаковой трассе.
4. Canonical events schema validation, exact counts, bounded queue overflow/write failure/drain/nonzero exit.
5. Metrics counts, histograms/units, labels без request IDs; Snapshot scraper invariance; dashboard JSON validation.
6. Full correctness/vet/build, Linux race и consumer; T10 trace gate закрыть только после фактического integration proof. Экспериментальные precision/performance gates не заменяются tests.
