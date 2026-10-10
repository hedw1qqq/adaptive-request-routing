# Контракты v1

Канонические контракты проекта; реализованный объём и evidence находятся в PROJECT_STATUS.md. Machine-readable schemas v1 добавлены в T02. Канонический список параметров: [configurations.md](../experiments/configurations.md).

## HTTP dataplane

`POST /v1/work`, Content-Type application/json. Обязательные поля: `schema_version`=1, `run_id` (строка до 64), `request_id` (строка до 128, уникальная в run), `work_index` (uint64), `work_class` (`short`/`long`). Seed workload передаётся репликам через конфигурацию, не берётся из запроса. Router пересылает body без чтения класса policy; class-aware routing не входит в v1.

200: JSON с теми же run_id/request_id, replica_id и проверяемым результатом; для delay — фиксированный payload. Диагностические длительности содержатся в replica events, не используются policy. 400 — неверный body; 413 — превышение размера; 503 — queue_full/router_overload/no_healthy; 502 — connection/reset/invalid upstream response; 504 — deadline. Ошибка имеет `error_code`, `request_id` если распознан, `replica_id` если назначен. Серверный injected 500 сохраняется как 500/upstream_5xx.

Допустимые пары для клиентского `/v1/work`: 400/invalid_request; 413/request_too_large; 503/queue_full,router_overload,no_healthy,unavailable; 500/upstream_5xx; 504/deadline; 502/transport_error,client_cancel,invalid_response,not_sent,internal_error. `unavailable`, `upstream_5xx`, `internal_error` дают client outcome=upstream_failure при сохранении исходного error_code. Enum public Outcome и admin errors не расширяет этот wire contract. Несогласованный status/code (например418/queue_full), неизвестный code или неверный body дают outcome/error_code=invalid_response, replica_id=null; исходный HTTP status сохраняется. Без HTTP status k6 timeout/transport обрабатывается отдельно. Таблица проверяется positive/negative fixtures T13.

Избыточный клиентский запрос/невалидный класс считается ошибкой генератора и делает confirmatory run недействительным. 200 считается успешным только при корректных идентификаторах и результате, а не только по HTTP status.

Router deadline D=2 s от принятия валидного запроса; client timeout=2.5 s. Отмена клиента распространяется вверх. Отдельный dial timeout=200 ms входит в D. Upstream RTT измеряется от начала единственной attempt до полного чтения body либо терминальной ошибки и включает transport wait. Policy-feedback latency — время от reservation до терминального исхода; включение локальной transport-задержки намеренно одинаково для всех.

## Публичный routing API и адаптеры

Канонические Go signatures, types, errors, ownership и Close/drain: [public-api.md](public-api.md). SelectAndReserve — внутреннее название атомарной операции публичного Pick; Initialize — New; ApplyHealth — SetAvailable. Не реализовывать второй несовместимый policy interface.

Balancer владеет accounting, monotonic reserve timestamps, epochs, RNG и estimator state. Complete принимает Lease+Outcome, сам вычисляет feedback elapsed; возвращает Completion с epochs и eligibility. HTTP adapter хранит request_id, status, upstream_duration и адреса отдельно; upstream_5xx нормализуется в Outcome upstream_failure. Client_cancel не обучает; not_sent требует Attempted=false. Duplicate/foreign lease возвращает typed error, не меняет state и не вызывает panic. Snapshot read-only даже для Peak, где **решающее** чтение score меняет state.

Select/reserve и Complete сериализованы одним mutex, network/disk I/O вне него. Старые epochs освобождают pending, но не обучают estimator и не меняют health failure streak. Policy не получает request class, fault timeline, server queue или ground-truth capacity. RNG routing отдельно от workload/fault/observations.

## Health и служебные HTTP

`GET /healthz`: 200, если процесс жив. `GET /readyz`: 200, если реплика готова принимать работу; при явном unavailable/injected-5xx fault — 503. Заполненная очередь и latency degradation не меняют readyz. `GET /metrics`: Prometheus format, отдельный административный listener. Health-запросы не занимают worker slot, не изменяют n_i и RTT estimator.

Общая health policy: probe каждые 200 ms, timeout 100 ms, с детерминированной по seed начальной фазой каждой реплики. UP→DOWN после 3 последовательных active failures либо 3 последовательных hard data failures. Hard: transport_error, deadline, upstream_5xx, invalid_response; queue_full/client_cancel исключены. Успешный data completion обнуляет passive streak, успешный probe — active streak. Два streak независимы.

DOWN держится минимум 2 s; затем два подряд успешных readyz probes возвращают UP. При переходе DOWN начинается новый epoch; при UP — ещё один, estimators сбрасываются по A05–A07: A06 zero/cold, A05/A07 r0, счётчики health failures обнуляются. Живые tokens не обнуляются: старые запросы продолжают учитываться в n_i и oldest pending до завершения. При пустом H — немедленный 503; panic fallback на DOWN отсутствует. Slow start отсутствует во всех основных политиках. Восстановление latency-only деградации происходит без смены health state.

## Control plane

Replica `PUT /admin/v1/state`: run_id, event_id, service_multiplier (>0), available (bool), fail_probability [0,1]. Полная замена, атомарное применение; одинаковый event_id с тем же body идемпотентен, с иным body — 409. Ответ: event_id, applied state, applied_at_utc, replica monotonic offset. Runner сохраняет planned/send/ack времена. При изменении режима уже выполняемые работы заканчивают с захваченным multiplier; ожидающие берут его при начале service. Fail decision берётся при admission; unavailable отклоняет новые data-запросы.

Для настоящего process-down runner использует Compose stop/start только выбранной replica; это отдельный тип события, а не HTTP-ошибка. После restart readiness подтверждается отдельно. Admin не управляет policy и не сообщает ей fault timeline. Доступ control plane ограничен сетью стенда; на будущее публичное размещение потребуется новое решение безопасности.

Технический предел истории admin в одном свежем процессе/run — 4096 уникальных event_id. При исчерпании новый ID отклоняется 503/event_limit без изменения состояния; replay сохранённого ID остаётся идемпотентным. Это ограничение памяти, не механизм workload. Worker slots 1–1024, waiting queue 0–65536; некорректный multiplier, приводящий к непредставимой duration/CPU count, отклоняется до применения. FIFO определяет порядок dispatch; при нескольких worker фактические start timestamps могут переставляться планировщиком.

Raw success с отсутствующим native timing сохраняет null и причину. Это не превращает ответ в HTTP failure, но запрещает H2 claim при непройденном measurement gate. Потери JSONL и ошибки записи учитываются; process exit при завершении ненулевой, если записи потеряны. Реплика пишет физический terminal event после остановки service, даже когда HTTP-клиент уже отменил запрос.

## Конфигурация и результаты

Config YAML: schema_version=1, protocol_version=2, experiment_id, scenario, algorithm, variant, seeds, replicas, workload, arrivals, deadlines, health, resources, observations. Unknown keys, отрицательные числа, дубли IDs, нестрого возрастающие event times и неизвестные algorithms — ошибка до запуска.

Поступления: `arrivals.start_rate_rps` и `stages[].transition=hold|ramp` явны в resolved config. Hold устанавливает rate в начале своей стадии; ramp изменяет предыдущую rate линейно. Прежний config без этих новых полей трактуется как hold с начальной rate первой стадии. Warmup не входит в stages config: pure resolver добавляет30s при α=.3 и затем оставшуюся часть при initial rate, выдаёт проектные offsets; actual t0 измеряет runtime. JSON/YAML loader запрещает скрытые YAML settings и проверяет embedded schema до typed decoding. [ADR0009](../adr/0009-config-load-resolution.md).

`initial_states` — отдельный ordered полный список состояний реплик до warmup; его нельзя превратить в measurement events@0 или сбросить при t0. Config без поля нормализуется в healthy states. `NewJobResolver(PlanOptions, Config).Resolve(plan_key, LoadIdentity)` выдаёт независимый job-resolution bundle с versioned schema и связью с checked plan/registration/template hash; arbitrary Job не принимается. Policy получает только routing.Config, без state timeline/workload ground truth. [ADR0010](../adr/0010-canonical-job-resolution.md).

Manifest JSON: schema_version=1, protocol_version=2, algorithm, variant, run_id, status, UTC start/end, commit, dirty flag, config_sha256, seeds, image digests, versions, machine/environment, phase bounds, workload profile, exclusions, artifact checksums. Успешный seal требует status=valid, завершённого accounting и непротиворечивого schema validation. Детальные поля файлов: [reproducibility.md](../experiments/reproducibility.md).

Control runtime: `NewController(runID, []AdminTarget, ControlOptions)` → `Initialize(ctx, Config)` → `RunEvents(ctx, TimeAnchor)` → `Close()`. Initialize хранит валидированный immutable snapshot, требует полного ACK до допуска measurement; recorder failure тоже закрывает допуск. Один controller обслуживает один fresh run без replay. Targets одного события исполняются параллельно, rows возвращаются в порядке config. `ProcessControl.Stop/Start(ctx,target)` обязан подтвердить состояние owned process; Start не заменяет readiness. Карта admin targets не поступает policy. [ADR0011](../adr/0011-control-timeline.md), [проверка](../development/t14-control-verification.md).

Timeline schema1 до первого real writer уточнена: phase/action/origin, attempted, nullable sent/ack/actual bounds/anchor uncertainty/server reports/failure reason обязательны. Applied требует валидированный ACK и host send/read-complete interval; failed bounds=null, not attempted timestamps=null. Initialization origin отдельный от measurement t0. `TimeAnchor.Origin` содержит host monotonic component; UTC wall steps не используются для elapsed. Unknown anchor uncertainty запрещает H1 timing claim; reported replica UTC только diagnostic. Raw/schema validation не подтверждает точность измерения или scientific eligibility.

`NewOwnedDocker(ctx,DockerOptions)` — конкретный ProcessControl; constructor readonly фиксирует local context/daemon, unique full-ID bindings и replica ownership/loopback mapping. Stop/Start проверяют identity/state до/после одной CLI invocation; нет recreate/retry/перепривязки портов. Snapshot показывает process generation, но не producer anchor; Start readiness проверяется отдельно. [ADR0012](../adr/0012-owned-docker-process-control.md), [проверка](../development/t14-docker-verification.md). O08 active-kill raw completeness/boot correlation ещё открыта.

`NewProducerClock(runID,launch)` создаёт bounded3-probe http.Handler для private runner listener; `DecodeProducerAnchor` строго читает actual k6 source marker, `Bind(anchor,hostReceipt,warmup)` проверяет owned probe ledger и однократно возвращает ProducerBinding с host monotonic TimeAnchor. Runner владеет listener/timeouts/network/stream reader. Probes выполняются в k6 setup до arrivals; один ARR_ANCHOR выводится iteration0 до data attempt, включая scenario.startTime и source clock samples. Sans endpoint marker passive, Bind запрещён. Schema1 `producer-anchor`/`producer-binding` и [ADR0013](../adr/0013-producer-clock-binding.md) фиксируют exact ACK/identity и формулу условного интервала.

В binding сохраняются все три host receive/send offsets и source timestamps для offline recomputation; launch/receipt UTC диагностические. Conditional width не absolute clock error: TimeAnchor.Uncertainty=null, clock_error_bound_ns=null, h1_eligible/h2_eligible=false. Measurement origin=estimated scenario origin+warmup; caller ждёт phase barrier перед RunEvents. Сейчас native k6 protocol test подтверждает цепочку; Docker producer/private listener/streaming runner integration и independent drift/step bound ещё не закрыты.
