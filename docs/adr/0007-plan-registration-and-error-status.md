# ADR 0007 — проверка регистрации плана и HTTP-классификация

10.10.2026. Принято по ревью T13/T14. Уточняет ADR0006; public routing API, protocol2 matrix и primary contrasts не меняются.

## Область и контракты

`load/core.mjs` классифицирует HTTP error только при согласованных status/code по HTTP v1. Несогласованные пары дают invalid_response; исходный HTTP status сохраняется. `503/unavailable` нормализуется в upstream_failure, как в router. Transport errors без HTTP status остаются отдельной веткой.

`internal/experiment` и `cmd/experiment` разделяют budget и registered planning. Budget допускает нулевые фазы и три произвольные положительные возрастающие E09 alpha для предварительной оценки; output всегда явно preliminary. Registered требует прочитанный strict JSON `protocol2_plan_registration`: n10/20, warmup90/180, drain5, cooldown30, schedule seed, окончательные три E09 alpha. Значения PlanOptions должны совпадать с регистрацией. CLI берёт их из файла и запрещает конфликтующие бюджетные flags.

Default E09 [.8,1,1.2] допускает null pilot source. Иные значения требуют source path+SHA256 к strict `e09_pilot_selection`, совпадающих rates, pilot block IDs1001–1003 и непустых ссылок path+SHA256 на исходные пилотные artifacts. Loader проверяет все hashes; пути относительны каталогу регистрации, без выхода из него, включая symlinks. Registration hash и E09 source попадают в output; будущий T15 manifest должен включить их и final rates. Это проверка происхождения файлов, а не доказательство научной корректности выбора onset. Научная проверка selection и полный T19 freeze остаются отдельными prerequisites.

## Состояние, риски и ограничения

Verified registration — непрозрачное значение с копией проверенных параметров, доступное только через loader. BuildPlan не доверяет произвольному flag «verified». План не запускает процессы и не выдаёт разрешение на main. Provenance hashes фиксируют прочитанные bytes; runner T15/T19 повторно проверяет их при seal/freeze, чтобы исключить изменения между планированием и запуском. Неверные JSON, неизвестные/повторные поля, NaN/Inf, дубли rates, отсутствие evidence и несогласованные phases отклоняются. Большие raw artifacts хешируются потоково, JSON metadata ограничены64KiB.

Абсолютная native погрешность пока неизвестна. В любом режиме precision_gate остаётся unverified; registered plan не означает H2 eligible. Требуемый bound относительно matched DAE/no_age задаёт metrics.md и ADR0002. Ни measured results, ни final preregistration этот commit не создаёт.

## Checklist и validation

1. Failing k6 fixtures: HTTP418/queue_full и другие несовместимые пары; positive table, включая unavailable; реальная bounded HTTP fixture.
2. Failing Go tests: E09 override, preliminary zero phases, registered phase mismatch, frozen n/seed/rates, missing/tampered pilot source/raw hash, strict JSON, path escape.
3. Реализовать pure planner/loader и CLI; literal468/738 jobs, pairing и budgets остаются прежними.
4. Обновить canonical configurations, AC07/AC10, T13/T14/T16/T19, handoff и status; schemas соответствуют loader.
5. Проверить k6 runtime, raw schemas, Go/vet/race, CLI и hosted CI; Issue T14 остаётся открыт до runtime acceptance.
