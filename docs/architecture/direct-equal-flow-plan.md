# T16 — следующий шаг: четыре равных direct-потока

24.10.2026, scoped plan по senior-architect. 26.10: [ADR0061](../adr/0061-equal-direct-calibration.md) принят, adapter и [короткий actual smoke/replay](../development/t16-equal-direct-verification.md) проверены; capacity qualification открыта. Нормативное основание — [methodology §2](../experiments/methodology.md). Текущие individual probes остаются отдельными предварительными наблюдениями; C_ref=null.

## Граница изменения

Один существующий k6-процесс отправляет суммарный arrival stream непосредственно четырём здоровым репликам. Маршрутизатора в пути нет. Нужны одновременная нагрузка, общий producer epoch и проверяемое равное распределение запросов. Не добавлять сервис, прокси, отдельную систему планирования или новую версию protocol/public routing API.

Рассмотренные варианты: четыре отдельных k6-процесса требуют согласования четырёх origins и увеличивают generator footprint; четыре scenarios требуют нескольких anchors и изменения текущего single-scenario parser. Для ограниченной калибровки выбрать один arrival scenario с циклическим назначением target по глобальному work_index modulo4. Это четыре равных под-потока одного детерминированного источника; независимость arrivals между ними не заявляется. Для здоровой deterministic capacity это допустимый явно зарегистрированный профиль. Если позже нужны независимые случайные потоки, квалифицировать их отдельно.

## Изменяемые модули и контракты

| Область | Минимальное изменение |
|---|---|
| load/workload.mjs | Внутренний optional request plan/endpoint selection; прежние вызовы с двумя аргументами сохраняют endpoint, counters, IDs, deadline, clock и summary |
| Новый pure load helper и direct wrapper | Строгая проверка ровно четырёх фиксированных replica IDs и соответствующих direct URLs; однозначный выбор по work_index; explicit opt-in; один monotonic epoch |
| scripts/calibration_direct.py / отдельный aggregate adapter | Переиспользовать prepare/capture/cleanup и bounded budgets; запускать все четыре реплики, собирать runtime/settings/logs каждой; сохранить старый single-target CLI/default |
| Offline reconciliation | Общий generator summary и общий cohort; отдельные cohorts и physical audits по ожидаемому target; никаких выдуманных per-replica k6 summaries |
| Артефакты | Отдельный auxiliary aggregate kind, input target mapping, exact source hashes, общий raw stdout и четыре physical streams; не выдавать за main execution artifact |
| Тесты | Pure selection, default regressions, malformed mapping, misrouted outcomes, duplicate/foreign IDs, accounting, failure/cleanup и actual short aggregate smoke |

Load-plan v1 и client-event v1 остаются прежними. Endpoint основного plan не должен скрывать effective targets: отдельный immutable mapping обязателен, включается в manifest и проверяется вместе с wrapper source. Не менять SDK binary ради JS wrapper: использовать существующий проверенный binary/reference, сохраняя свежую JS source closure. Изменения main source readers нужны только если новый wrapper действительно включается в main; для auxiliary direct adapter это не требуется.

## Учёт и вычисления

1. Для каждого actual work_index восстановить ожидаемую реплику по mapping; проверить уникальность и непрерывность индексов при D=0. Все actual attempts учитываются, включая transport/timeout errors без physical record.
2. Проверить global P/A/C/D без подстановки target counts вместо k6 counters. Drops сохраняются; при D>0 run не квалифицирует capacity. Для actual target groups проверить сумму counts и равенство распределения с допустимой разницей одного запроса при непрерывных индексах.
3. Для каждого physical stream использовать существующий audit_replica_stream. Physical request может принадлежать только назначенной реплике; повторная physical attempt на другой реплике — ошибка. Successful response должен иметь совпадающие replica_id, request_id, class и physical success.
4. Measurement cohort — actual send offsets общего monotonic origin, включая завершения после окна. Общие и per-target p50/p95/p99 рассчитываются из соответствующих raw intervals. Не складывать и не усреднять per-target p99.
5. Aggregate rate — rate всего генератора, а не rate каждой реплики. На графиках и в inputs явно показывать aggregate offered и фактические target rates. Решение по C_ref следует нормативным goodput/error/p99 критериям и трём повторам; per-target summaries служат дополнительной диагностикой.

## Ресурсный профиль — обязательное условие переноса C_ref

Факт текущего кода: single-target helper задаёт cpus=1, CPU0, GOMAXPROCS1; main Compose builder задаёт CPU set/memory/GOMAXPROCS без quota. Поэтому старые individual runs нельзя автоматически использовать как final-profile qualification.

Минимальный путь — direct adapter принимает явный ресурсный профиль будущего main config, включая отсутствие CPU quota, и сохраняет resolved Compose и actual readback. Для старого single-target режима default quota1 остаётся прежним; отсутствие quota задаётся отдельным явным значением и проверяется по NanoCpus/CpuQuota/CpuPeriod. Не добавлять quota в public main config без отдельного ADR. [ADR0062](../adr/0062-compose-cpu-bandwidth-requests.md) добавляет main readback отсутствия собственного HostConfig bandwidth limit в created snapshot; full runtime enforcement/coverage этим не доказываются.

До новых qualification runs выбрать и сохранить конкретные CPU sets, GOMAXPROCS, memory и deadline для generator/router/каждой replica; проверить disjointness, доступность и фактические settings. Значения здесь не утверждаются по догадке. Сначала короткий aggregate smoke, затем sweep/три повтора в выбранном профиле. Результаты предыдущего quota1 профиля сохраняются отдельно.

## Риски и ограничения

- Один генератор может стать bottleneck. Проверка 1.5×max planned rate, stdout/backpressure, VUs, CPU/memory и отсутствие drops обязательны отдельно. Успешный HTTP ответ не доказывает headroom.
- Методическая начальная оценка VU=ceil(1.5λ_max·timeout_seconds) может превышать текущий helper limit2048. Не обрезать её молча и не менять deadline ради прохождения. Сначала оценить память и бюджет; при необходимости обоснованно расширить bounded input limit отдельной проверяемой правкой.
- Четыре лога увеличат offline audit и I/O; общий event budget остаётся явным до запуска. Не анализировать следующую серию параллельно с нагрузкой.
- Operator readiness не подтверждает host isolation. Перед полноценными измерениями предупредить об играх/загрузках/стриминге, приложения автоматически не закрывать.
- Go monotonic full-call не доказывает native H2 absolute accuracy; precision/H1 alignment/main eligibility не повышаются этим adapter.
- При execution/accounting failure остановить группу, сохранить попытку и очистить только собственные ресурсы. Обычный overload outcome не удалять и не повторять автоматически.

## Последовательность и приёмка

1. Учесть [operator stop individual группы](../development/t16-replicas234-calibration.md):24.10 были6audited runs и седьмой audit pending;26.10 седьмой fresh audit завершён без новой нагрузки.11jobs не запускались. Группа не completed18, общий exporter не запускать. Автор вновь разрешил ограниченные измерения26.10; использовать новый план/IDs, старые raw не перезаписывать.
2. Реализовать bounded aggregate selection и reconciliation с focused tests; подтвердить неизменность default single-target пути.
3. Проверить simulated interruption/failure, четырёхрепличный short smoke и независимый fresh replay raw. Manifest сохраняет все исходные файлы и source/input identities; final C_ref остаётся null.
4. Зафиксировать final resource profile и проверить actual readback, затем выполнить заранее заданную сетку/повторы/уточнение pass-fail bracket≤5%. Не суммировать individual rates вместо измерения aggregate.
5. Выполнить generator headroom, warmup, overhead и остальные T16 gates перед matched pilot/freeze. Main budget согласуется отдельно; independent backup T15 по-прежнему не выполнен и не блокирует этот инженерный шаг.

Готовность adapter: все перечисленные проверки имеют фактические артефакты и проходят из чистого checkout; каждый input/target/physical mismatch отвергается; прежние single-target defaults сохранены; никакой scientific PASS не выводится из одного smoke. Обновить PROJECT_STATUS/HANDOFF/T16 Issue после реализации, а не считать этот план выполненной задачей.
