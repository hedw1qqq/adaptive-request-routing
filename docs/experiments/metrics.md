# Метрики и знаменатели

Для новой цели сохраняются определения full-call SLO/errors/send cohorts ниже. [P2-HTTP-1](http-router-amendment-v2.md) в редакции2 задаёт SLO-goodput=S_≤100ms/T, первичную5s send cohort C и вторичные raw1/2s freeze windows; это план нового adapter, не уже реализованные metrics IDs. G1 не использует native H2 и не отменяет full-call/fault precision. Исторические H1/H2/H3 сохраняют свои gates.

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

## Два клиентских интервала и precision gate

**full_call_duration_ns** (поле duration_ns сохраняется как его однозначный alias) — bracket непосредственно до HTTP call и после полного ответа/ошибки. Включает blocked/connect/send/wait/receive; logging и последующая JSON validation вне интервала, корректность результата влияет на outcome. Legacy/default source — Date.now с1ms resolution и wall-clock limitations. Opt-in direct source по [ADR0051](../adr/0051-monotonic-direct-calibration.md) — Go monotonic ns из pinned SDK-модуля, с отдельным clock_source/epoch/anchor. Interval definition/SLO100ms/p50/p95/p99 не меняются. Storage ns и minimum observed delta нового source не absolute accuracy/resolution proof. ±1ms protocol sensitivity сохраняется консервативно; historical/new source не объединять как однородный измеритель.

Привязка origin: [ADR0013](../adr/0013-producer-clock-binding.md) сохраняет actual scenario.startTime, setup probe source и host monotonic samples. `conditional_interval_width_ns` — ширина projection при допущениях постоянного offset/no steps; это не измеренная accuracy. Unknown drift/error остаётся null, H1 gate не закрывается одним probe RTT. Setup control probes исключены из workload counters; first marker logging вне full-call timing, overhead проверяется E10.

Direct monotonic source использует actual Go ScenarioState.StartTime с monotonic component и offsets относительно него; source ns не Unix ms. Host binding и native/Compose SDK integration реализованы по ADR0052–0060; direct marker сам по себе по-прежнему не даёт H1 alignment gate и absolute accuracy proof. Native HTTP k6 ниже остаётся wall-based, не заменяется monotonic full-call; H2 precision требует самостоятельного evidence. SDK bridge overhead входит в E10.

**native_http_duration_ns** — k6 Response.timings.duration=sending+waiting+receiving [R16](../research/references.md#r16). Не включает начальный DNS/connect. Исходное float ms сохраняется как native_http_duration_ms, перевод в integer ns однократным округлением; не округлять сначала до integer ms. Для отсутствующего/невалидного timing — null с причиной, а не 0. H2 использует success p99 именно native duration; successful event без native timing делает H2 dataset invalid. Отдельно сохранить timings.blocked/connecting/tls_handshaking для диагностики; не суммировать перекрывающиеся фазы.

T13/T16 обязаны проверить реализацию часов закреплённого k6, преобразование единиц и измерительную цепочку; сохранить precision report. Требуемый обоснованный bound δ_native≤min(0.05 ms, .005·min(pilot native p99 DAE, pilot native p99 no_age) на E01 α=.5). Измеренная resolution не равна absolute accuracy; если bound не подтверждён, H2=measurement-limited. В manifest раздельно: full_call_clock/resolution, native_clock/resolution/error_bound_ns и evidence reference. Ни сама float-форма API, ни единицы ns не доказывают точность.

В H2 рядом обязательны full-call p99, SLO violations/errors и blocked/connect timings; утверждение относится только к HTTP exchange. Router spans не заменяют клиентское измерение. Квантили nearest-rank: q_p=sorted[ceil(p·n)] (индекс от1); n=0 → null. Везде указывать interval_name, а не неопределённое «latency».

Публиковать n успехов и ошибочных исходов при каждом tail estimate. Таймауты — цензурированные времена обработки; не подставлять timeout как успешную latency и не делать вид, что истинная p99 выполнения известна. Если есть много ошибок, «улучшение p99 успехов» может быть selection bias.

## Adaptation time

Использовать **operational stabilization time**, не скрытый «момент оптимальности». Для E05/E06/E07 анализировать ступенчатые границы t0. Для E03 оценивать только возврат нагрузки в t=90: 30 s всплеск слишком короток для отдельной устойчивой reference-фазы и трёх подтверждающих окон.

1. За reference взять последние 60 s соответствующей неизменной post-event фазы; для E03 после восстановления нагрузки — последние 60 s run. Для E05 degraded plateau reference=[120,180), recovered=[240,300). Для E06 down reference=[90,120) (30 s, отдельно помечено), restored=[240,300). Для E07 reference=[300,360).
2. Reference содержит pooled success p95, error fraction и средний вектор selection shares. Reference stable, если каждые его 10 s bins находятся в ±10% по p95 (абсолютный floor 1 ms), ±0.01 по errors и L1-distance≤0.1 по shares относительно pooled reference; bin с <100 successes делает latency stability неопределённой.
3. Найти самый ранний старт 10 s окна после t0, с которого **три последовательных неперекрывающихся окна** удовлетворяют тем же допускам, целиком до следующего события. Adaptation=t_start−t0; earliest reporting time — t_start+30 s. Применять событие по acknowledged interval, публиковать uncertainty времени применения.
4. Кандидатные старты — t0+k·10 s, k≥0; три окна должны завершиться до границы фазы. Horizon для времени старта = последний проверяемый grid start, не полная длительность фазы. Если stable reference отсутствует, adaptation=null, reason=unstable_reference. Если окна не найдены до окончания фазы — right_censored с horizon, не подставлять horizon как наблюдённое время.

Вычислительное уточнение [ADR0041](../adr/0041-operational-stabilization.md): все три метрики относятся к одним client send cohorts; reservations присоединяются по request_id. Reference shares — arithmetic mean10s-bin vectors, p95/errors — pooled reference. Недостаточные candidate observations оставляют earliest adaptation неопределённой, если более ранний triple нельзя исключить; это unavailable, не доказанная right censoring. Reference из будущего конца plateau делает метрику retrospective: t_start+30s — confirmation lower bound, не готовность online detector; поздние terminals/reference учитываются отдельно. Эти конвенции не меняют primary H1/H2/H3.

Малая adaptation к плохому равновесию не означает хорошего качества: одновременно показать violations/goodput и peak overshoot. Для E08 — phase lag/overshoot по периодам, а не единственное adaptation number. Lag определить как сдвиг 0–30 s, максимизирующий корреляцию demeaned offered rate и success p95 в 5 s bins; равные максимумы — меньший сдвиг, константный/пустой ряд — null. Selection oscillation = среднее по соседним 5 s bins значения суммы по репликам абсолютных изменений share; peak overshoot p95 = max post-event 5 s p95 минус reference p95, при недостатке successes — null. Это описательные показатели, не доказательства причинной устойчивости. Recovery unavailable разложить на inject→DOWN, restart→UP и UP→stabilization. H1 использует первые 5 s DAE/no_age, H3 — первые 60 s DAE/Peak. Это независимые от reference primary endpoints. First age-induced decision измеряется отдельно: время первого решения после события, где winners with/without age на одной паре различаются; если такого нет, right-censored. Этот диагностический counterfactual не является эффектом целой альтернативной траектории.

Конвенции [ADR0042](../adr/0042-temporal-diagnostics.md): lag шаг5s, overlap-specific Pearson с exact tie selection;≥100successes в каждом5s bin, missing bins не удалять. E08 plateau reference — pooled последние10s каждого30s plateau, с явным обозначением descriptive tail. Для обычного post-event overshoot reference stable по ADR0041; к5s grid добавляется full5s end-aligned tail window при неполном делении фазы. Нельзя усреднять p95/скрывать missing windows или считать циклы независимыми runs.

## Диагностические метрики Prometheus (проектные имена)

`arr_requests_total{component,outcome}`; `arr_request_duration_seconds{component,outcome}` histogram; `arr_upstream_attempts_total{replica}`; `arr_policy_decision_seconds` histogram; `arr_replica_inflight{replica}`; `arr_replica_oldest_pending_seconds{replica}`; `arr_replica_available{replica}`; `arr_replica_queue_depth{replica}`; `arr_replica_executing{replica}`; `arr_log_dropped_events_total{component}`; process CPU/RSS/GC и container throttling отдельно.

Allowed labels имеют ограниченные enum и N IDs. request_id, URL, error text и work_index не labels. Run ID хранится в manifest и выделенной scrape-сессии, не создаёт неограниченных series в одном длительном TSDB. Scrape=1 s; slow queries Grafana не меняют политику. Fixed histogram boundaries (ms): 1,2,5,10,20,50,100,200,500,1000,2000,2500,+Inf. Версии библиотек и единицы проверить при реализации. Dashboard p99 является приближением [R11](../research/references.md#r11), окончательная оценка — из raw.

## Диагностика age и неоднородности

Event-series visualization по [ADR0046](../adr/0046-raw-event-figure-inputs.md):5s client-send bins, последний partial bin имеет собственную ширину; success quantiles exact nearest rank, drain completions сохраняются в исходном send cohort. Completion throughput считается отдельно по terminal offsets и может включать sends из warmup. Mean target rps — exact rational integral piecewise-linear LoadPlan, не discrete planned count. V04 selection share относится ко всем reservations; selected n_before и sampled candidate inflight/age имеют разные знаменатели. Отсутствующие snapshots дают null+reason, наблюдённый idle0 остаётся0. Means по decisions не time-average и не server queue. V05 grouped full-call duration histogram даёт ECDF=P(X≤x), CCDF=P(X>x) на success sample; errors сохраняются отдельной массой и counts. При>4096distinct durations/class/run вся кривая unavailable, не truncated tail; per-run counts/quantiles сохраняются. Requests не становятся independent repetitions из-за новой визуализации.

[ADR0044](../adr/0044-router-clock-diagnostics.md) фиксирует offline clock/first-event convention. Возрастные flags считать по всем joined router receipts, measurement counts по client send cohort; sampled traces не источник первого события. Request success bracket задаёт conditional translation client−router с±1ms sensitivity; empty intersection/missing successes оставляют alignment unavailable. Это не absolute accuracy. First post-event age-change при ambiguous boundary остаётся null; отсутствие в полном router stream — right_censored с horizon interval. Health absence — first_recorded transition not_observed, не доказанное отсутствие перехода. DOWN→UP — same-recorder duration; inject/restart/UP→stabilization — только conditional intervals с явным порядком/unknowns, без UTC subtraction или clamp.

В DAE и no_age считать обе стоимости на уже выбранной паре без дополнительных RNG draws, clocks или estimator updates; использовать один tie draw для обеих виртуальных оценок. Сохранять счётчики age_active и age_changes_winner, первое время изменения выбора; exploration/m=1 исключены из этого сравнения. Нельзя вызывать Peak Get повторно ради логирования. Sampled pair traces: candidate IDs, n_before, oldest_age, f/s либо projected peak, scores, winner/no_age_winner, selected_reason; sampling детерминирован отдельным observation seed и не влияет на policy RNG. Счётчики — по всем решениям, traces — по 1% decisions; observer effect проверяется E10. В no_age диагностический hypothetical β=.5 не изменяет реальный β=0.

E11/E11b: success latency, violations и queue time по work_class; реализация — [ADR0049](../adr/0049-physical-class-diagnostics.md). Queue/service samples включают все started physical attempts send cohort, также завершившиеся ошибкой; non-started stages остаются null с отдельными counts. Request/replica/boot-domain join и полнота stream обязательны. Known loss/reconciliation failure → invalid, отсутствующее подтверждение tail → unavailable; physical aggregates в обоих случаях null, не средние по сохранившемуся subset.

Class service occupancy — **cohort service-time share**, сумма recorded service durations данного класса / сумма durations всех started attempts cohort, включая drain и partial service до ошибки. Это attribution worker time, не CPU-seconds и не time-window utilization executing/c; временные оси boots/replicas не выравниваются через UTC. Nominal requested-service exposure (configured base service>L) и observed class fraction отделены от measured client SLO fraction; E11b не имеет configured base exposure при L=100ms. Эти сведения не доказывают фактический client SLO lower bound. Истинные worker counts/queue используются только offline, не в policy. Cost: CPU/accepted, CPU/terminal, CPU/success и абсолютный CPU; нулевые знаменатели null. Снижение стоимости за счёт отказов не считать полезностью без errors/goodput.

Уточнение reference: [ADR0002](../adr/0002-clock-and-epoch-implementation.md); reference каждой политики — минимальная positive finite per-run native p99 по трём валидным pilot blocks 1001–1003, не Peak. При missing/nonpositive reference gate не пройден.
