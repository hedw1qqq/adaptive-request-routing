# Переменные и конфигурация — protocol 2, schema v1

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
| workload.profile / mean_service_ms / response_bytes | delay / 10 / 256 |
| workload.distribution | deterministic в core; mixture в E11 |
| workload.long_fraction / short_ms / long_ms | E11: .05/5/105; E11b: .05/6/86, обе mean10 ms |
| arrivals.reference_capacity_rps | Из frozen calibration manifest, не выдумывать |
| arrivals.stages | Длительности и rates в requests/s, рассчитанные из αC_ref; после округления сохранить числа |
| arrivals.preallocated_vus / max_vus | Из калибровки генератора; в серии фиксированы и равны для исключения динамического allocation |
| deadlines.router_ms / client_ms / dial_ms | 2000 / 2500 / 200 |
| router.max_inflight / request_limit_bytes | 4096 / 4096 |
| health.probe_interval_ms / probe_timeout_ms | 200 / 100 |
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
