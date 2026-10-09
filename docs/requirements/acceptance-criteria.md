# Приёмка системы и исследования

| Gate | Условие | Свидетельство | Связанные требования |
|---|---|---|---|
| AC01 Docs | Все предусмотренные файлы, ссылки и термины согласованы | Проверка комплектности и review протокола | NF10 |
| AC02 Config | Неверные schema/keys/ranges rejected до запуска | Negative fixtures, resolved-config test | F01 |
| AC03 Dataplane | Один request→одна попытка, правильные ошибки | End-to-end counts, failure/cancel tests | F02, F05–F06 |
| AC04 Replica | Workers/FIFO/queue cap исполняются | Наблюдаемые queue/service times и cancellation tests | F03, F07 |
| AC05 Policies | A01–A07 соответствуют формулам | Boundary/tie/seed/update/epoch tests | F04 |
| AC06 Concurrency | Нет race, double complete, отрицательных n | Race/stress и after-drain reconciliation | NF01, NF04 |
| AC07 Observation | Raw complete, bounded labels, CPU/queue видимы | Event-schema checks, known counts | F09, NF03 |
| AC08 Runner | Interrupted и invalid runs не теряются | Dry-run, failure injection, manifest/checksum audit | F10, NF11 |
| AC09 Calibration | Generator/router/replicas измерены отдельно | Curves, VU/rate validation, C_ref definition | NF05 |
| AC10 Protocol | Seeds/tuning/n/durations зарегистрированы до main data | Frozen commit/tag и preregistration record | F12 |
| AC11 Study | E01–E11 и обязательные дополнительные серии выполнены либо отклонение заранее согласовано | Run index, invalid log, coverage matrix | F11, NF09 |
| AC12 Statistics | Correct cohorts, block CI, errors рядом с latency | Fixtures, analysis review, effect tables | NF12 |
| AC13 Reproduction | Другой clean checkout восстанавливает analysis и выбранные runs | Reproduction report и hashes | F13, NF02 |
| AC14 Thesis | Выводы следуют из данных, ограничения включены | Traceability claim→figure→artifact | NF10 |

Для текущего документационного этапа проверяется AC01 и подготовленность AC02–AC14; их выполнение не заявляется. Дополнительные gate-specific условия и способы проверки указаны в каждой T-задаче.

Блокирующие дефекты: скрытые retries, подмена неотправленного запроса успешным, потеря events, смешение training/main, алгоритм с доступом к fault ground truth, неверная единица latency. Косметические недостатки dashboards не равны провалу научной части, но фиксируются в handoff.
