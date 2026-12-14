# Нефункциональные требования

| ID | Требование | Критерий и граница |
|---|---|---|
| NF01 Корректность | n_i≥0, tokens завершаются ровно один раз | Инварианты и race/stress tests; after-drain n=0 |
| NF02 Воспроизводимость | Версии, seeds, окружение и config закреплены | Любой reported result имеет полный manifest и input hashes |
| NF03 Наблюдаемость | Метрики объясняют причины ухудшения | Client/router/replica intervals, traffic, errors, queues, resources |
| NF04 Ограничение памяти | Bounded queue, admission и event buffer | Нет неограниченного накопления при E09; overflow логируется |
| NF05 Стоимость | Измерить CPU, memory, allocation, lock contention | Не обещать абсолютный RPS до calibration; H5 — отдельная гипотеза |
| NF06 Переносимость | Воспроизводимый Linux/Compose профиль | Windows/WSL2 дополнительно, с зафиксированной виртуализацией |
| NF07 Расширяемость | Новая policy не меняет dataplane | Публичный routing API, встроенные PolicyID/validation/switch, external consumer, общие contract tests; внешний plugin registry не заявляется |
| NF08 Безопасность стенда | Admin не опубликован наружу, secrets отсутствуют в Git | Проверка Compose exposure, manifest/log redaction |
| NF09 Экспериментальная честность | Нельзя получать future/admin ground truth в policy | Dependency boundary test/review; нулевой доступ к timeline |
| NF10 Сопровождение | Документы и реализация согласованы | Изменения формул/семантики требуют ADR и повторной регистрации |
| NF11 Отказоустойчивость runner | Interrupted run сохраняется | status=aborted/invalid, продолжение создаёт новый run_id |
| NF12 Повторяемость анализа | Одинаковый набор inputs даёт одинаковые aggregates | Закреплённая версия аналитики и analysis seed |

Не устанавливаются вымышленные SLA типа «миллион RPS» или «нулевые накладные расходы». Router признаётся достаточно быстрым для основной серии, когда fast-endpoint calibration поддерживает 1.5×λ_max без generator drops и router_overload; если нет — уменьшить размер workload/серии до preregistration или ограничить выводы.

Точные precision/tolerance для rate delivery, data completeness и CI — в методике, не в произвольных CI performance thresholds. Производительность shared CI runners не используется как научный baseline.

NF03 включает раздельные full-call/native intervals и precision report, age-mechanism counters/trace и observer-effect checks. NF10 проверяет protocol2 и API v1 по ADR0001. Ограниченная O(1) вычислительная сложность не обещает O(1) lock wait или production SLA.
