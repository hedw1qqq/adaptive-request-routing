# T06 — проверка публичного lifecycle

Документ фиксирует объём этапа T06; актуальные интегрированные policies и последующие проверки находятся в PROJECT_STATUS.md.

09.10.2026. Реализованы New/Pick/Complete/SetAvailable/Snapshot/Close и stable errors. RR/Random дают минимальный рабочий selection path для lifecycle; остальные IDs имеют типизированные параметры, но New явно отклоняет пока не интегрированные политики. Их интеграция и формулы — T09–T11, не результат T06.

Проверено: default cap4096 и отдельный cap1 fixture; no healthy; атомарные выдача/освобождение; один победитель среди100 concurrent Complete; foreign/nil/copied/duplicate lease; invalid outcome не потребляет обязательство; ErrClock освобождает и исключает обучение; timeout Close закрывает выдачу, сохраняет lease и допускает последующий drain. New копирует config/replica inputs. Snapshot возвращает независимые копии и не изменяет RNG/state.

Список pending двусвязный: remove middle/head/tail O(1), retained завершённый lease не удерживает живую цепочку. После10000 последовательных cycles внутренние head/tail=nil, inflight0; registry completed tokens отсутствует. Stress64×200 requests и concurrent1000 DOWN/UP переходов с8000 completions проходят без race/негативного accounting. Старые epochs сохраняют n/A, late completion не eligible. Эти counts — нагрузка тестов корректности, не performance measurements.

Выполнено: `go test ./...`, `go vet ./...`; Linux Go1.27.2 `go test -race ./...`; отдельный `tests/consumer` `go test -race ./...`. Consumer использует только публичный import и проверяет lifecycle/drain/errors. Фактические hosted CI gates фиксируются в PROJECT_STATUS и Issue, не предполагаются успешными по локальному результату.

Осталось вне T06: HTTP cancellation/health serialization, reset/learning hooks latency policies и full-policy contract suite после T10/T11; raw decision diagnostics T12. Eligibility receipt — основание для будущего health adapter, не реализованный active health manager.
