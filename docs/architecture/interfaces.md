# Контракты v1

Все имена ниже — **проектируемые интерфейсы этого репозитория**, не утверждение о существующих API. Реализацию и machine-readable schemas добавляет Sol. Канонический список параметров: [configurations.md](../experiments/configurations.md).

## HTTP dataplane

`POST /v1/work`, Content-Type application/json. Обязательные поля: `schema_version`=1, `run_id` (строка до 64), `request_id` (строка до 128, уникальная в run), `work_index` (uint64), `work_class` (`short`/`long`). Seed workload передаётся репликам через конфигурацию, не берётся из запроса. Router пересылает body без чтения класса policy; class-aware routing не входит в v1.

200: JSON с теми же run_id/request_id, replica_id и проверяемым результатом; для delay — фиксированный payload. Диагностические длительности содержатся в replica events, не используются policy. 400 — неверный body; 413 — превышение размера; 503 — queue_full/router_overload/no_healthy; 502 — connection/reset/invalid upstream response; 504 — deadline. Ошибка имеет `error_code`, `request_id` если распознан, `replica_id` если назначен. Серверный injected 500 сохраняется как 500/upstream_5xx.

Избыточный клиентский запрос/невалидный класс считается ошибкой генератора и делает confirmatory run недействительным. 200 считается успешным только при корректных идентификаторах и результате, а не только по HTTP status.

Router deadline D=2 s от принятия валидного запроса; client timeout=2.5 s. Отмена клиента распространяется вверх. Отдельный dial timeout=200 ms входит в D. Upstream RTT измеряется от начала единственной attempt до полного чтения body либо терминальной ошибки и включает transport wait. Policy-feedback latency — время от reservation до терминального исхода; включение локальной transport-задержки намеренно одинаково для всех.

## Локальный интерфейс policy (языконезависимый)

| Операция | Вход | Выход и инвариант |
|---|---|---|
| Initialize | Immutable PolicyConfig, IDs, RNG seed, monotonic start | Пустая история, r0, счётчики 0 |
| SelectAndReserve | RequestMeta без work_class, monotonic now | DecisionToken либо typed rejection; ровно одна reservation |
| Complete | Token, Observation, monotonic now | Ровно одно n_i−−, удаление pending; duplicate completion — invariant violation |
| ApplyHealth | ReplicaID, transition, now | Изменить healthy pool и epoch без обращения к сети |
| Snapshot | now | Диагностические bounded gauges; не меняет выбор и PRNG |

Token: opaque unique ID, replica_id, epoch at reserve, reserve_time, pending-list handle. Observation: terminal enum, attempted bool, http_status nullable, feedback_duration_ns, upstream_duration_ns nullable. Терминальные enum: success, upstream_5xx, queue_full, transport_error, deadline, client_cancel, invalid_response. Не было reservation — нет Complete. Reservation есть, но отправка не состоялась — Complete обязателен с attempted=false и причиной. Связь с request_id хранится для trace, не в labels Prometheus.

Select и reservation атомарны относительно других выборов. Complete атомарно освобождает accounting до следующего выбора. Старые epochs после DOWN/UP освобождают своё состояние, но не обновляют новый estimator и health failure streak. Используются monotonic durations; wall-clock только для сопоставления файлов. Random stream для routing отделён от workload и fault RNG.

## Health и служебные HTTP

`GET /healthz`: 200, если процесс жив. `GET /readyz`: 200, если реплика готова принимать работу; при явном unavailable/injected-5xx fault — 503. Заполненная очередь и latency degradation не меняют readyz. `GET /metrics`: Prometheus format, отдельный административный listener. Health-запросы не занимают worker slot, не изменяют n_i и RTT estimator.

Общая health policy: probe каждые 200 ms, timeout 100 ms, с детерминированной по seed начальной фазой каждой реплики. UP→DOWN после 3 последовательных active failures либо 3 последовательных hard data failures. Hard: transport_error, deadline, upstream_5xx, invalid_response; queue_full/client_cancel исключены. Успешный data completion обнуляет passive streak, успешный probe — active streak. Два streak независимы.

DOWN держится минимум 2 s; затем два подряд успешных readyz probes возвращают UP. При переходе DOWN начинается новый epoch; при UP — ещё один, estimators сбрасываются в r0, счётчики health failures обнуляются. Живые tokens не обнуляются: старые запросы продолжают учитываться в n_i и oldest pending до завершения. При пустом H — немедленный 503; panic fallback на DOWN отсутствует. Slow start отсутствует во всех основных политиках. Восстановление latency-only деградации происходит без смены health state.

## Control plane

Replica `PUT /admin/v1/state`: run_id, event_id, service_multiplier (>0), available (bool), fail_probability [0,1]. Полная замена, атомарное применение; одинаковый event_id с тем же body идемпотентен, с иным body — 409. Ответ: event_id, applied state, applied_at_utc, replica monotonic offset. Runner сохраняет planned/send/ack времена. При изменении режима уже выполняемые работы заканчивают с захваченным multiplier; ожидающие берут его при начале service. Fail decision берётся при admission; unavailable отклоняет новые data-запросы.

Для настоящего process-down runner использует Compose stop/start только выбранной replica; это отдельный тип события, а не HTTP-ошибка. После restart readiness подтверждается отдельно. Admin не управляет policy и не сообщает ей fault timeline. Доступ control plane ограничен сетью стенда; на будущее публичное размещение потребуется новое решение безопасности.

## Конфигурация и результаты

Config YAML: schema_version, experiment_id, scenario, algorithm, seeds, replicas, workload, arrivals, deadlines, health, resources, observations. Unknown keys, отрицательные числа, дубли IDs, нестрого возрастающие event times и неизвестные algorithms — ошибка до запуска.

Manifest JSON: schema_version, run_id, status, UTC start/end, commit, dirty flag, config_sha256, seeds, image digests, versions, machine/environment, phase bounds, workload profile, exclusions, artifact checksums. Успешный seal требует status=valid, завершённого accounting и непротиворечивого schema validation. Детальные поля файлов: [reproducibility.md](../experiments/reproducibility.md).
