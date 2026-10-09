# Метрики и знаменатели

## Исходы

Для измерительной фазы длины T: P — planned iterations; A — фактически начатые HTTP requests; C — запросы из A с терминальным client outcome после drain; S — корректные 200; F=C−S. Требуется C=A. Успешный ответ позднее L=100 ms — success для error rate, но SLO violation. Drops=P−A учитываются отдельно с оговоркой об округлении arrival stages.

| Метрика | Определение |
|---|---|
| Offered target | P/T, а для ramp — также λ(t) |
| Actual send rate | A/T |
| Cohort goodput | S/T, по запросам, отправленным в фазе; включает их completions в drain |
| Completion throughput | Число терминальных completions внутри окна / длина окна, по completion timestamp |
| Completion success throughput | Только успешные completions внутри окна / длина окна |
| Error rate | F/A; включены timeout, connection, 5xx, invalid body, cancellation; причины отдельно |
| SLO violation fraction | (F + число успешных с duration>L)/A |
| Planned-demand failure fraction | (P−S_≤L)/P; отдельно от SUT violation fraction; при drops run invalid для основной inference |
| p50/p95/p99 success | Эмпирические квантили client duration только корректных successes |
| Terminal duration quantiles | Квантили длительностей всех client outcomes; это не скрытое время выполнения оборванных запросов |
| Router overhead | Local decision/validation/response spans; CPU-seconds/A, allocations/op, bytes/op |
| Replica occupancy | executing/c, waiting/Q (при Q=0 вместо отношения абсолютный waiting), inflight |
| Selection share | Число reservations к i / все reservations в окне |

Client duration начинается до HTTP call и включает blocked/connect/send/wait/receive; JSON-логирование происходит после фиксации terminal time. Стандартный k6 `http_req_duration` не включает первоначальный DNS/connect [R16](../research/references.md#r16), поэтому основной client duration измеряется через Date.now() вокруг вызова. Сохранять также Response.timings для диагностики, но не суммировать перекрывающиеся фазы без проверки реализации. Unit — ns в raw, s в Prometheus, ms в графиках. Для k6 целые ms умножаются на 1000000 только для единиц; `clock_resolution_ns=1000000` обязателен. Наносекундная точность клиента не заявляется. Квантили — nearest-rank: q_p = sorted_x[ceil(p n)] с индексом от 1; для n=0 — null, не 0.

Публиковать n успехов и ошибочных исходов при каждом tail estimate. Таймауты — цензурированные времена обработки; не подставлять timeout как успешную latency и не делать вид, что истинная p99 выполнения известна. Если есть много ошибок, «улучшение p99 успехов» может быть selection bias.

## Adaptation time

Использовать **operational stabilization time**, не скрытый «момент оптимальности». Для E05/E06/E07 анализировать ступенчатые границы t0. Для E03 оценивать только возврат нагрузки в t=90: 30 s всплеск слишком короток для отдельной устойчивой reference-фазы и трёх подтверждающих окон.

1. За reference взять последние 60 s соответствующей неизменной post-event фазы; для E03 после восстановления нагрузки — последние 60 s run. Для E05 degraded plateau reference=[120,180), recovered=[240,300). Для E06 down reference=[90,120) (30 s, отдельно помечено), restored=[240,300). Для E07 reference=[300,360).
2. Reference содержит pooled success p95, error fraction и средний вектор selection shares. Reference stable, если каждые его 10 s bins находятся в ±10% по p95 (абсолютный floor 1 ms), ±0.01 по errors и L1-distance≤0.1 по shares относительно pooled reference; bin с <100 successes делает latency stability неопределённой.
3. Найти самый ранний старт 10 s окна после t0, с которого **три последовательных неперекрывающихся окна** удовлетворяют тем же допускам, целиком до следующего события. Adaptation=t_start−t0; earliest reporting time — t_start+30 s. Применять событие по acknowledged interval, публиковать uncertainty времени применения.
4. Если stable reference отсутствует, adaptation=null, reason=unstable_reference. Если окна не найдены до окончания фазы — right_censored с horizon, не подставлять horizon как наблюдённое время.

Малая adaptation к плохому равновесию не означает хорошего качества: одновременно показать violations/goodput и peak overshoot. Для E08 — phase lag/overshoot по периодам, а не единственное adaptation number. Lag определить как сдвиг 0–30 s, максимизирующий корреляцию demeaned offered rate и success p95 в 5 s bins; равные максимумы — меньший сдвиг, константный/пустой ряд — null. Selection oscillation = среднее по соседним 5 s bins значения суммы по репликам абсолютных изменений share; peak overshoot p95 = max post-event 5 s p95 минус reference p95, при недостатке successes — null. Это описательные показатели, не доказательства причинной устойчивости. Recovery unavailable разложить на inject→DOWN, restart→UP и UP→stabilization. Main H1 использует violations в первых 60 s, а не этот зависимый от reference secondary endpoint.

## Диагностические метрики Prometheus (проектные имена)

`arr_requests_total{component,outcome}`; `arr_request_duration_seconds{component,outcome}` histogram; `arr_upstream_attempts_total{replica}`; `arr_policy_decision_seconds` histogram; `arr_replica_inflight{replica}`; `arr_replica_oldest_pending_seconds{replica}`; `arr_replica_available{replica}`; `arr_replica_queue_depth{replica}`; `arr_replica_executing{replica}`; `arr_log_dropped_events_total{component}`; process CPU/RSS/GC и container throttling отдельно.

Allowed labels имеют ограниченные enum и N IDs. request_id, URL, error text и work_index не labels. Run ID хранится в manifest и выделенной scrape-сессии, не создаёт неограниченных series в одном длительном TSDB. Scrape=1 s; slow queries Grafana не меняют политику. Fixed histogram boundaries (ms): 1,2,5,10,20,50,100,200,500,1000,2000,2500,+Inf. Версии библиотек и единицы проверить при реализации. Dashboard p99 является приближением [R11](../research/references.md#r11), окончательная оценка — из raw.
