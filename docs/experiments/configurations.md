# Переменные и конфигурация — protocol 2, schema v1

**Область:** ниже сохранён protocol 2. Для новой темы предложено [P2-HTTP-1](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md): другой будущий объём, инженерный G1 и обязательные независимые C-age/C-Peak, ещё без runtime/freeze. Старые H1–H5, численные правила и зарегистрированные/raw артефакты не переименовываются. Новый план не исполняется существующим CLI автоматически.

Все численные значения в этом разделе — **проектные настройки**, не результаты. Единый источник параметров: этот файл и формулы [algorithms.md](../architecture/algorithms.md). В реализации все значения должны попасть в resolved config; скрытых defaults нет.

## Факторы

| Тип | Переменные |
|---|---|
| Независимые основные | algorithm+variant, scenario E01–E11b, offered rate α, service multiplier, доступность |
| Независимые дополнительные | N, request mix, EWMA/DAE parameters, worker/queue profile, instrumentation |
| Зависимые | p50/p95/p99, SLO violations, goodput, errors, adaptation time, CPU/request, allocations, memory |
| Контролируемые | host/resources, transport, payload, workers/queue, deadline, health policy, seeds, warmup, duration, build |
| Наблюдаемые confounders | host background load, throttling, GC, clock skew, disk I/O, generator drops |

Изменение более одного основного фактора допускается только в явно названном сценарии. Профили timer и CPU анализируются раздельно.

## Поля YAML-конфигурации

| Группа / поля | Тип, единицы, начальное значение |
|---|---|
| schema_version / protocol_version / experiment_id | 1 / 2 / непустая строка |
| scenario / algorithm / variant | ID из matrix, A01–A07; default/no_age/single/no_explore/with_age по algorithms; несовместимые пары отклоняются |
| seeds.workload/routing/fault/order | uint64, отдельные потоки; сохраняются всегда |
| replicas.count / workers / queue_capacity | 4 / 4 / 64; положительные count/workers, queue≥0 |
| replicas.endpoints | Явные уникальные id и URL, порядок фиксирован |
| initial_states | Ровно одно `{replica_id,state}` на endpoint в том же порядке; apply+ACK до warmup, сохраняются через t0. Для прежнего config отсутствие означает явные healthy defaults после загрузки |
| workload.profile / mean_service_ms / response_bytes | delay / 10 / 256 |
| workload.distribution | deterministic в core; mixture в E11 |
| workload.long_fraction / short_ms / long_ms | E11: .05/5/105; E11b: .05/6/86, обе mean10 ms |
| arrivals.reference_capacity_rps | Из frozen calibration manifest, не выдумывать |
| arrivals.start_rate_rps / stages | Начальная целая rate; duration_s в целых ms, целые rate_rps≤10^9 и transition=hold/ramp. αC_ref округляется и сохраняется до execution |
| arrivals.preallocated_vus / max_vus | Из калибровки генератора; в серии фиксированы и равны для исключения динамического allocation |
| deadlines.router_ms / client_ms / dial_ms | 2000 / 2500 / 200 |
| router.max_inflight / request_limit_bytes | 4096 / 4096 |
| health.probe_interval_ms / probe_timeout_ms | 200 / 100; timeout строго меньше interval (runtime health contract) |
| health.failures / successes / cooldown_ms | 3 / 2 / 2000, точная state machine в interfaces |
| policy.* | τ и коэффициенты по algorithms; неизвестные поля для выбранной policy отклоняются |
| observations.slo_ms / scrape_interval_ms | 100 / 1000 |
| observations.window_s / adaptation_window_s | 5 / 10 |
| observations.pair_trace_fraction / seed | .01 / block+400000; отдельный от routing RNG |
| observations.raw_buffer_capacity | 65536 events на Go writer/runner ingestion buffer; overflow invalidates confirmatory run; k6 stdout учитывается отдельно |
| resources | CPU sets/quotas, memory limits, GOMAXPROCS для каждого процесса; без универсальных значений |
| events | offset_s, event_id, replica_ids, type, target state; строго упорядочены |

SLO=100 ms — исследовательская граница, не SLA реальной системы. Порог не меняется при ухудшении workload. CPU-профиль калибруется под тот же масштаб порядка 10 ms, но реальные значения публикуются отдельно.

## Seeds и pairing

Pilot block IDs 1001–1003; confirmatory 2001–2010, резерв до 2020 только по заранее выбранному размеру серии. Для блока b: workload seed=b; routing seed=b+100000; fault seed=b+200000; order seed=b+300000. Один и тот же блок/сценарий имеет одинаковую последовательность классов и fault schedule для всех политик. Это не обещает побитового совпадения времени поступления.

Класс и intrinsic service demand детерминированы по (workload_seed, work_index), без replica_id и policy. Уникальный work_index назначается глобальным индексом итерации сценария; реализация обязана проверить семантику API закреплённой версии k6. Порядок завершения и число запросов на конкретной реплике не должны менять последующую последовательность workload. Fault randomization основана на (fault_seed, event_id, work_index), а не на порядке goroutines.

S1/S4a используют blocks 2001–2010 (до2020 при n20); вторичные 5-repeat series — 2001–2005; 3-repeat — 2001–2003. Ни одна серия не перенастраивает параметры. Полный scope и 468/738 workload runs — scenarios.md.

В финальной серии один default-only config на cell; resolved config, hash и описание назначения параметров обязательны. Машинно-читаемый schema создаётся в T02 по этому контракту.

## Регистрация параметров плана (T14 → T19)

`experiment resolve-job --config <healthy-common.json> --plan-key <key from plan> --run-id <new-id> --endpoint <http://router:8080/v1/work>` применяет canonical mapping и выводит bundle по job-resolution schema. Общие plan flags совпадают с `plan`; registered добавляет `--mode registered --registration <path>`, без budget overrides. Template передаёт профильную C_ref/VUs/resources; policy, scenario, seeds, initial states и measurement timeline задаются планом. CPU требует отдельного CPU template. Bundle сохраняет registration SHA/source/rates и normalized template hash, но не подтверждает калибровку. Точные границы — [ADR0010](../adr/0010-canonical-job-resolution.md).

По [ADR0007](../adr/0007-plan-registration-and-error-status.md) предварительный `experiment plan --mode budget` всегда выводит kind=protocol2_budget_plan и preliminary=true. Нулевые phase budgets разрешены для оценки; такой output не является preregistration. `--e09-rates .65,.85,1.05` задаёт три alpha для предварительного расчёта; это пример синтаксиса, не рекомендуемые экспериментальные значения. Defaults остаются .8/1/1.2.

`experiment plan --mode registered --registration <path.json>` читает strict JSON по [plan-registration schema](../../schemas/v1/plan-registration.schema.json). Все поля обязательны: schema_version1, protocol_version2, kind=protocol2_plan_registration, primary_blocks10/20, warmup_seconds90/180, drain_seconds5, cooldown_seconds30, schedule_order_seed uint64, e09_rates и nullable e09_source. CLI запрещает budget flags в registered mode даже при равном значении. Go BuildPlan получает VerifiedRegistration через LoadRegistration и проверяет точное совпадение n/phases/seed/rates; произвольного verified boolean нет. Warmup180 сохраняет первые30s подключения и увеличивает вторую фазу до150s; одинаково для всех runs, после pilot до freeze.

E09 rates — ровно три finite positive strictly increasing alpha, не requests/s. После выбора перевод λ=αC_ref делается resolved workload config; нельзя повторно подставить defaults. При default [.8,1,1.2] e09_source может быть null. При другой сетке обязателен `{path, sha256}` к [e09-pilot-selection](../../schemas/v1/e09-pilot-selection.schema.json): kind=e09_pilot_selection, schema1/protocol2, pilot_block_ids=[1001,1002,1003], совпадающие e09_rates и непустой список inputs `{path, sha256}`. Input может быть sealed pilot manifest, raw/summary или отчёт выбора onset с привязкой к данным; T16/T19 проверяют научное обоснование и полноту цепочки. Сам hash не подтверждает onset/validity.

Все reference paths используют `/`, относительны **каталогу registration JSON**, включая inputs внутри selection; запрещены абсолютные пути, drive prefixes, пустые/dot segments и symlink escape. SHA256 —64 lowercase hex; Go loader проверяет существование regular files и содержимое всех ссылок. Metadata≤64KiB; большие raw хешируются потоково. Python schema validator проверяет структуру и ranges, но не filesystem/hashes. Output registered сохраняет kind=protocol2_registered_plan, preliminary=false, registration_sha256, e09_source и final e09_rates; это только проверенная регистрация параметров планировщика. Frozen configs/manifest T15/T19 должны включить эти поля и повторно проверить hashes перед freeze/запуском. Main budget authorization, precision, calibration и остальные unverified_prerequisites этим режимом не подтверждаются.
