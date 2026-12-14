# Публичная Go-библиотека routing — контракт v1

Это каноническая **спецификация API**. Модуль: github.com/hedw1qqq/adaptive-request-routing; импортируемый пакет: github.com/hedw1qqq/adaptive-request-routing/routing. Фактический объём реализации — PROJECT_STATUS.md и [T06 verification](../development/t06-verification.md); наличие спецификации не доказывает готовность всех policies. Приватность репозитория требует обычного доступа потребителя к исходникам, но не делает пакет internal. Стенд демонстрирует библиотеку; промышленная готовность не заявляется.

## Граница и типы

Публичный Balancer владеет policy, RNG, healthy pool, epochs, reservations и pending list под одним mutex. Transport, active probes, HTTP statuses, network addresses, Prometheus и experiment runner принадлежат адаптерам. ReplicaID — непустая уникальная строка, URL хранится у HTTP-адаптера. Work class, admin timeline, серверная очередь и истинная скорость в API отсутствуют.

| Тип | Контракт полей |
|---|---|
| Config | PolicyID, Variant (default/no_age/single/no_explore/with_age), MaxInflight, FeedbackPenalty (D), EWMA/Peak/DAE durations и коэффициенты; immutable после New; пары и effective параметры обязаны соответствовать algorithms, неизвестные/неприменимые поля отклоняются |
| Replica | ID; InitiallyAvailable bool; непустой статический набор, порядок сохраняется |
| Options | RoutingSeed uint64; Clock с Now() time.Time для monotonic elapsed; nil Clock означает системные Go monotonic timestamps, test clock только через ту же опцию |
| Lease | Непрозрачный instance-owned token; публично доступны ReplicaID() и read-only Decision(); внутренние reserve time, epoch и linked-list handle не изменяемы потребителем |
| Outcome | Attempted bool, Kind enum: success/upstream_failure/queue_full/transport_error/deadline/client_cancel/invalid_response/not_sent; без HTTP status и пользовательских IDs |
| Completion | ReplicaID, ReservationEpoch, CurrentEpoch, FeedbackDuration time.Duration, Eligible bool; immutable receipt для логирования и health-адаптера |
| Snapshot | Копия доступности, epochs, n, oldest age и estimator state; bounded O(N), без live pointers |
| Decision | Sequence/At, WaitDuration/ComputeDuration, ReplicaID/Epoch, PolicyID/Variant/Reason, InflightBefore/OldestAge, ScoreSeconds/ScoreKnown, fixed Candidates[2]/CandidateCount, HypotheticalWinner, AgeActive/AgeChangesWinner; immutable value, не содержит workload |
| Candidate | ReplicaID/Epoch/Inflight/OldestAge, actual/hypothetical score и сохранённые EWMA/Fast/Slow/Peak values; meaningful только fields выбранной policy |
| Error | Stable errors, различимые через errors.Is: ErrInvalidConfig, ErrNoHealthy, ErrOverloaded, ErrClosed, ErrUnknownReplica, ErrForeignLease, ErrAlreadyCompleted, ErrInvalidOutcome, ErrClock |

Сигнатуры ниже — договорённость о форме API, не код продукта.

| Операция | Семантика |
|---|---|
| New(config Config, replicas []Replica, options Options) (*Balancer, error) | Проверка всех полей, независимый state; не запускает сеть/goroutines |
| (*Balancer).Pick() (*Lease, error) | Clock.Now внутри сериализованной операции; no RequestMeta; атомарно выбирает и резервирует до возврата |
| (*Balancer).Complete(lease *Lease, outcome Outcome) (Completion, error) | Считает feedback от reserve до своего monotonic now, ровно один раз освобождает; caller не может подставить произвольный RTT |
| (*Balancer).SetAvailable(id ReplicaID, available bool) error | Идемпотентное присваивание; epoch меняется только при фактическом переходе; reset estimator по A05–A07 на UP |
| (*Balancer).Snapshot() Snapshot | Read-only проекция, не выполняет Peak observe(0), не меняет RNG/timestamps/state |
| (*Lease).Decision() Decision | Immutable value receipt исходного Pick, bounded candidates[2], без clocks/Get/RNG; fields по ADR0004 |
| (*Balancer).Close(ctx context.Context) error | Запрещает новые Pick сразу; ждёт n_total=0; уже выданные leases по-прежнему принимаются Complete |

## Жизненный цикл и ошибки

New → Pick → caller делает одну попытку → Complete. Каждый успешный Pick требует Complete даже при отказе от отправки. not_sent допустим только с Attempted=false; success и upstream outcomes — с true; client_cancel допустим с обоими значениями. Некорректный Outcome возвращает ErrInvalidOutcome **без потребления lease**; caller должен передать исправленный терминальный outcome. Повторный Complete возвращает ErrAlreadyCompleted, не уменьшает n и не обучает. Чужой/nil lease — ErrForeignLease. Эти ошибки не вызывают panic.

Успешный Complete удаляет запись из общего pending storage; retained lease хранит собственный completed flag, поэтому завершённые tokens не образуют неограниченный глобальный реестр. Копирование ссылок lease не создаёт новое обязательство. Clock failure при Complete всё равно освобождает валидный lease один раз, не обучает, возвращает receipt с Eligible=false и ErrClock; при Pick отказ происходит до reservation.

Complete thread-safe; один победитель при гонке cancel/response. Старый epoch освобождает accounting, но Eligible=false для обучения и passive health. Receipt позволяет health-адаптеру отфильтровать поздние события. Attempted=false/client_cancel не обучают. HTTP upstream_5xx отображается адаптером в upstream_failure.

Close идемпотентен, context timeout не отменяет серверные запросы и не сбрасывает leases. После timeout библиотека остаётся закрытой для Pick, Complete разрешён; повторный Close может дождаться drain. Ответственность отменить и завершить transport остаётся у caller. Нет background TTL, способного скрыто освободить ещё живую работу. Память ограничена O(N+MaxInflight); непотреблённый lease занимает admission до Complete.

## Конкурентность и зависимости

Все mutable transitions линейризуются общим state lock. Clock.Now вызывается внутри него и должен быть быстрым и монотонным; пользовательский Clock не вызывает Balancer повторно. Сеть, диск, callback metrics и ожидание drain выполняются вне lock. Выбор O(1) для P2C, O(N) для full LIF; lock wait не обещается O(1). Snapshot O(N). Статическое membership: нельзя повторно использовать ReplicaID для другого физического экземпляра без SetAvailable(false/true) или нового Balancer.

В HTTP adapter адреса сопоставляются по ReplicaID; health-manager вызывает SetAvailable. Пассивные outcomes передаются с epoch из Completion. У библиотеки нет собственных health probes, HTTP retries, фонового scheduler и Prometheus registry.

## Приёмка

T03: отдельный consumer Go module с явной зависимостью на локально собранный модуль импортирует routing, без internal. T06: public API lifecycle, foreign/duplicate/invalid outcomes, concurrent Complete, Close timeout/drain и old epoch проходят contract/race tests. T10/T11: один и тот же API для всех policies, no-age отличается только β. T25: consumer воспроизводится из чистого checkout. Реализация и tests существуют; свежие bounded проверки04.11.2026 приведены в аудите новой темы, полная приёмка T25 отдельно.

Расширение membership, weights, callback API и semver stability после v1 требуют отдельного ADR; сейчас не входят в обязательный продукт. Совместимое addition Lease.Decision для обязательных T12 observations принято до freeze в [ADR0004](../adr/0004-immutable-decision-observations.md); accessor реализуется без callbacks/IO. WaitDuration — только mutex routing; ожидание внешнего health lock в него не входит. RR/Random/LIF/P2C-LIF и exploration имеют ScoreKnown=false: dimensionless n нельзя выдавать за score_seconds.

## Граница расширяемости

В текущей реализации PolicyID — enum, выбор и validation реализованы switch в пакете. Новая встроенная policy требует изменения config/selection/estimator и тестов, но не HTTP dataplane. API подключения стороннего scoring plugin/registry без изменения библиотеки не реализован и не заявляется.
