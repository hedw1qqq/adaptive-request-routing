# Потоки запросов и измерений

```mermaid
sequenceDiagram
    participant C as k6
    participant R as Router
    participant P as Policy and accounting
    participant B as Replica
    participant E as Event writer
    C->>R: POST work, unique request_id
    R->>P: Pick / atomic SelectAndReserve
    alt Healthy candidate and admission available
        P-->>R: Token, replica_id
        R->>B: Single HTTP attempt
        B->>B: FIFO wait, worker service
        B-->>R: Response or terminal failure
        R->>P: Complete(lease, outcome)
        P-->>R: n decremented, estimator updated
        R-->>C: Result or typed error
        R-->>E: Router terminal event
    else Rejected
        P-->>R: no_healthy or router_overload
        R-->>C: 503
        R-->>E: Rejection event without token
    end
    C-->>E: Client terminal event
```

Timeout и client cancellation проходят через тот же единственный Complete. Завершение response body или ошибка чтения определяют терминальный момент attempt. Поздняя доставка ответа после терминального события не создаёт второго Complete. Полное освобождение ресурсов upstream проверяется отдельно: локальное завершение ещё не доказывает прекращение работы на сервере.

## Измеряемые интервалы

Client duration: от фактического начала HTTP-вызова до ответа/ошибки; включает connection setup и ожидание. Router decision: ожидание state mutex + вычисление выбора + reservation. Router overhead вне upstream: локальные интервалы validation/selection/response handling; не вычисляется вычитанием независимых p99. Replica queue/service: локальные интервалы одной реплики; correlation по request_id выполняется offline.

Фазы run: warmup, measurement, drain. Membership в анализируемую выборку определяется **временем отправки клиента**, а не завершения; хвосты таких запросов добираются в drain. Для completion-throughput временные окна определяются завершением; это отдельный показатель. Ошибки до попадания в router видны в client events. Planned-but-dropped k6 iterations присутствуют в generator counters, но не получают фиктивного client latency.

```mermaid
flowchart TD
    C[Client terminal events] --> V[Artifact validation]
    R[Router decisions and terminal events] --> V
    B[Replica queue and service events] --> V
    T[Planned and applied fault timeline] --> V
    M[Prometheus and resource samples] --> V
    V --> A[Per-run metrics]
    A --> S[Paired effect estimates and intervals]
    S --> F[Thesis figures and tables]
```

Go-события собираются через bounded asynchronous writer. Для k6 v1-профиль использует одну структурированную JSON-строку терминального события в stdout на запрос; runner читает поток, отделяет события от служебного вывода и сохраняет client-events.jsonl. Это дополнительный observer overhead, который обязательно проверяется на E10 и при калибровке генератора. Custom extension k6 не требуется. Потерянные события подсчитываются, никогда не замалчиваются; confirmatory run с потерями raw client/router событий invalid. Probe и admin events имеют отдельный event_type и не попадают в пользовательские throughput/latency.

Контроль времени: Go-компоненты используют monotonic clock для durations; UTC и runner acknowledgement — для совмещения. В k6 full-call измеряется Date.now() с миллисекундным разрешением для SLO, а H2 использует отдельный native Response.timings.duration без DNS/connect и с обязательным precision gate; offset берётся от barrier на том же клиентском хосте. Разные источники/точность и границы интервалов фиксируются в manifest; full-call resolution не переносится на native timing и наоборот. Runner записывает отношение wall/monotonic времени на каждом измерительном хосте; обнаруженный clock step больше 1 ms делает run invalid. Медленный clock slew отмечается как ограничение, не «исправляется» вычитанием времён разных процессов. Межхостовые абсолютные timestamps не вычитаются для вычисления latency; неопределённость времени fault injection показывается на графике.

Public API и библиотечный lifecycle — [public-api.md](public-api.md). Sampled policy-traces и per-decision age counters по [metrics](../experiments/metrics.md) объясняют механизм без изменения RNG или дополнительных Peak Get. Native H2 timing и full-call SLO хранятся одновременно; события без одного из требуемых измерений не подменяются нулём.
