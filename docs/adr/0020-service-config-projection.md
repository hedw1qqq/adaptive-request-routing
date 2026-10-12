# ADR 0020 — resolved config в запуске сервисов

12.10.2026, T14. Scoped senior-architect plan; routing API, формулы и HTTP work/admin contracts не меняются.

## Проблема и решение

Текущий manual CLI router строит Policy через ConfigFor, поэтому не может передать произвольные explicit policy параметры из resolved config. Общий Compose runner обязан исполнять saved config. Выбран additive `--config <JSON/YAML>` у router и replica, использующий существующий bounded strict LoadConfig. Добавление множества независимых flags потребовало бы повторной валидации/serialization; перемещение Config из experiment потребовало бы большого несвязанного refactor. Command layer может импортировать experiment для pure startup projection; routing/health/router/replica не импортируют experiment и не видят timeline или ground truth.

`Config.RouterStartup(runID)` возвращает RouterStartup: HTTP router.Config, routing.Config, health.Config, RoutingSeed, RawBufferCapacity, ObservationSeed, TraceFraction, Resources и ConfigSHA256. `Config.ReplicaStartup(runID,id)` возвращает ReplicaStartup: replica.Config, RawBufferCapacity, Resources и тот же ConfigSHA256. Это pure validated копии; нет listeners/files/goroutines/runtime changes. Hash — SHA256 canonical json.Marshal(normalized Config), включая explicit policy zeros; не hash исходного YAML и не T15 seal. RunID отдельный от experiment_id, обязательный, valid UTF-8/nonblank/без control и<=64bytes. Replica ID обязан присутствовать в membership; order URLs из config сохраняется.

Router получает explicit policy через RoutingConfig, deadline/dial/admission/body/profile/result size, health durations/counters, routing seed и observation seed/fraction/raw buffer. Health scheduler seed=seeds.fault, как в существующем functional Compose; RNG scheduler и replica fault не разделяют состояние. Replica получает workers/queue/workload/all intrinsic demand parameters/workload+fault seeds/raw buffer. Initial_states/events применяет только Controller с ACK до warmup; сервисы не исполняют timeline при запуске. Client timeout/arrival/analysis/SLO settings принадлежат generator/analysis, не подменяются сервисными defaults.

В config mode router допускает только config/run-id/listen/admin-listen/replica-admin/trace-file/health-file; replica — config/run-id/id/listen/admin-listen. Эти identity flags обязательны (в том числе явный id у replica); `--version` с config запрещён. Любой другой явно заданный flag отвергается даже при равном значении. Router admin URLs должны точно покрыть config membership. Health file обязателен, trace file обязателен при fraction>0. Manual mode остаётся прежним. Config/override/membership/path-requirement ошибки обнаруживаются до startup files/listeners.

GOMAXPROCS из Resources применяется явно к отдельному service process до workers/health goroutines и сохраняется в diagnostics; in-process test restores прежний runtime при выходе. CPU set/memory enforce+inspect выполняет будущий creator, startup не подтверждает resource_verified. Один line `ARR_SERVICE_CONFIG <JSON>` в stderr содержит schema1/protocol2/kind=service_configuration, role/run_id/replica_id(nullable), actual gomaxprocs и startup projection. Нет path/env/token или полного timeline. Write failure прерывает startup до listening. Stdout scientific streams/schema не расширяются. Diagnostic payload не является manifest/seal или evidence физических CPU limits.

ReplicaStartup также возвращает HTTPWriteTimeout=router deadline+1s. Внутренний diagnostic сохраняет имена полей вложенных Go structs (например `Deadline`, `TauFast`, `Mean`); durations выражены в ns. Replica timeout имеет явное поле `http_write_timeout_ns`. Payload ограничен MaxConfigBytes (1MiB), short write считается ошибкой. Будущий collector должен сравнить diagnostic с ожидаемой projection и inspect, а не доверять одному объявленному hash.

Service membership дополнительно требует уникальных data URL после router normalization (`url.Parse(...).String()` без завершающих `/`) и replica ID без `=` — разделителя deployment flag `ID=URL`. Эти ограничения проверяются pure startup projection для обоих roles до diagnostic/files/listeners. Общий routing API и HTTP identity contract не ограничиваются CLI-разделителем. Config.Validate проверяет общий формат; успешная validation сама по себе ещё не подтверждает startup-совместимость.

## Исполняемые ограничения

Config health probe timeout должен быть строго меньше interval, как уже требует health.New; equal раньше проходил loader, но был неисполним. Исправить loader/Python parity и документацию до кода startup. Это executable validation correction, без прежних научных runs и без изменения health state machine.

Фиксированный ServePair write timeout3s не покрывает произвольный router deadline из config. Additive internal `ServePairWithTimeout(..., writeTimeout)` задаёт positive bounded timeout<=11min; прежний ServePair делегирует3s. Config services используют router deadline+1s (canonical2s сохраняет3s), header/read/idle/drain прежние. Deadline самого запроса и один upstream attempt неизменны. Replica handler прекращается через upstream request cancellation; write timeout не заменяет workload limit.

## Проверка / риски

Поле потеряно/заполнено default → hand-checked non-default startup projections, uint64 max, zero beta/epsilon/queue/trace, всех policies/variants и alias mutation negatives. Смешанные flags → tests до artifact creation. GOMAXPROCS → startup diagnostic + restoration tests. Ошибочный diagnostic writer → no boot/listen/files. Invalid config/null/extra/foreign id/health equality → fail before IO. Actual compiled router+replica с non-default config проверяют payload/workload/trace score/counters/drain и hash через независимый Python audit; fixture purpose=functional, научные flags false. Runtime process restart/ownership/resource probes, полнота measurement window и seal остаются следующим общим runner/T15 этапом.

Checklist реализации — [service-config-plan](../architecture/service-config-plan.md). Независимое финальное review всего diff после тестов. T14 не закрывается по одному projection.
