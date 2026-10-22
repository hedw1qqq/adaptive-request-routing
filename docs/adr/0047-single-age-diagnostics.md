# ADR0047 — age diagnostics для варианта single

Принято 22.10.2026. Исправление T17, без изменения protocol 2, public API или routing semantics.

Контракт `single` в algorithms.md и `routing.ConfigFor` меняет только `tau_slow=tau_fast`. Beta остаётся .5; Go `selectLatencyLocked` рассчитывает same-pair age counterfactual для всех DAE variants при policy selection двух healthy candidates. Случай одной доступной реплики `m=1` не является вариантом `single`: в Go он возвращается до pair/counterfactual calculation.

Python router_diagnostics ошибочно запрещал age flags у `variant=single`, возвращал not_applicable вместо first-event diagnostics и содержал негативный тест, закреплявший это несоответствие. Удалить только variant exclusion. Exploration/rejection/non-DAE flags по-прежнему запрещены; changed требует active. Для single first-age/censoring и hypothetical beta=0 имеют то же определение, что для default, но estimator timescales соответствуют записанной конфигурации. No_age сохраняет обратное hypothetical beta=.5.

Проверка: расширить существующий Go fake-clock decision test вариантом Single; Python positive tests для single при действующих registered parameters, clear no-change/right-censor semantics и fresh raw→analysis integration. Прежний отрицательный случай заменить реальным нарушением receipt (не variant name). Focused Go/race и Python checks обязательны; действительные неизвестные precision/freeze gates не повышать. Это обнаруженный и исправляемый дефект admission аналитики, не новая исследовательская гипотеза и не результат производительности.
