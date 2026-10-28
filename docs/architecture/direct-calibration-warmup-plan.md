# T16 — ступенчатый прогрев direct calibration

27.10.2026, scoped plan по senior-architect. Основание — [methodology §4](../experiments/methodology.md) и retained1500rps run: median одно-секундных measurement cohorts меняется75.33→21.46ms. Это descriptive transient, не доказательство причины/нормативной stationarity. Старые10+10s observations не повышать до C_ref.

## Минимальное решение

Переиспользовать существующий load-plan v1 и поддерживаемую zero-duration rate transition из Go ResolveLoad. Optional CLI `--connection-rate <rps>` задаёт первые30s общего `--warmup`; затем instantaneous step к `--rate` и оставшийся warmup+measurement при этой интенсивности. `--warmup` остаётся полным offset measurement, не только временем второй ступени. Для следующего diagnostic plan: warmup90s=30s connection+60s target, measurement30s. Connection rate450rps — явный вспомогательный input; это не объявление final C_ref/α. Main использует .3×registered C_ref по прежнему контракту.

Без option схема single-stage и100,000event bound сохраняются. С option: integer1≤connection_rate≤target,30≤warmup≤90, measurement10–120s; planned events≤200,000. Для1500/1550rps с450rps connection и90+30s получаются148,500/153,000planned events; размер stdout по прежнему наблюдению примерно100MB/run, существующий hard capture limit128MiB не увеличивать. VU≤2048, deadlines2.5s/drain5s, quotas/cpus/ownership/cleanup/raw guards остаются прежними. Это opt-in бюджет, не разрешение запуска без readiness и не scientific qualification.

## Изменяемые места и контракты

- scripts/calibration_direct.py: pure bounded schedule builder, optional validation/CLI и его использование в run; без отдельного executor.
- scripts/calibration_equal.py: передать тот же option; общая origin/target mapping/cohorts не меняются.
- tests/equal_direct_check.py: независимо восстановить optional staged plan из captured inputs; legacy absence сохраняет прежний single stage.
- Focused unit tests: exact zero-duration transition/planned count, invalid types/phases/budget, legacy defaults/limits. Existing shared k6 already поддерживает step; добавить bounded real staged equal fixture в hosted CI с существующим SDK, без нового rebuild.
- Documentation/status/handoff/Issue16: фактические guards/evidence; старые control/source snapshots не менять. Новые groups получают свои source hashes.

Public routing/HTTP APIs, Go planner, schemas, формулы и main warmup не изменяются. Не переносить auxiliary connection rate в registered reference capacity. Отдельный новый API или persistence слой не нужен.

## Приёмка и порядок

1. Негативные/legacy tests → builder+CLI+checker → focused/full Python → actual hosted staged equal replay+cleanup.
2. Проверить source provenance нового adapter и source closure, сохранить exact scripts в measurement group до dispatch. Новые source snapshots могут отличаться от прежних; не требовать ложного равенства и не переписывать историю.
3. Только после green CI и новой readiness выполнить заранее заданные1500/1550rps с90+30s; ожидаемый бюджет до25min включая последовательные audits, HTTP4min. Стоп при первом execution/audit failure, без автоматического retry; overload сохранить как исход.
4. Проверить последние три10s warmup bins по goodput/median и visits каждой replica. Сравнивать полные measurement cohorts, не среднее p99 bins. Это проверка достаточности90s прогрева, не готовая квалификация host/headroom/precision/C_ref. Если требуется180s warmup, сначала новый ограниченный raw/resource budget; не ослаблять критерий ради current helper cap.

Основные риски: увеличение offline CPU/RAM/времени и stdout. Существующие200kcohort/128MiBstdout limits сохраняют верхнюю границу; неправильный budget отвергать до создания resources. Legacy compatibility и отсутствие inferred PASS обязательны. Main budget остаётся отдельным согласованием.

## Дополнение 28.10: возможность отдельного 110s пилота

Основание — [повторы](../development/t16-equal-direct-repeats.md): у1500/seed1002 фиксированный90s warmup не прошёл предзаданный5%rule. Ретроспективные поздние bins дают только основание проверить новый профиль. Решение: расширить **только opt-in staged** верхнюю границу общего warmup с90до110s. Первые30s по connection-rate остаются частью общего warmup; при110+30s measurement начинается в110s, заканчивается в140s. Без connection-rate прежний максимум90s/defaults/100k limit сохраняются; staged200k events и128MiB capture также сохраняются. Другие профили/публичная библиотека/main registration не меняются.

Затронуты существующий builder/CLI help, независимый checker и synthetic tests для offline reader. Это расширение диапазона входа, без нового state/формата/schema. В checker независимо восстановить stages и проверить диапазон/бюджет. Приёмка: точные counts178500/184000 для1500/1550rps,450rps connection/110+30s; measurement cohort начинается в110s, legacy90s и прежние raw сохраняют значение;111s и превышение event budget отклоняются. Общий Python suite и hosted staged fixture обязательны; Go policy/API не меняются.

По сохранённому stdout1550/1002:103207786bytes на153000events. Линейная оценка нового184000event run ≈124.1MB, ниже128MiB; **это оценка, не гарантия**, overflow остаётся ошибкой с сохранением partial raw. Для120+30s оценка199500events≈134.6MB уже выше128MiB:120s не поддерживать и capture limit не повышать. Бюджет новых runs и их source snapshots замораживаются отдельно; readiness предыдущей группы исчерпана. Никаких запусков/автоматического retry в этой инженерной доработке.

Порядок: boundary/regression tests → минимальное расширение builder/checker → focused/full tests → exact CI/review → отдельный свежий план и готовность ПК. Новый110s профиль — exploratory calibration, его нельзя объединять с90s серией или переименовать в confirmatory. Исходные FAIL/окна/criterion остаются без изменений, C_ref=null до новых проверок. Обновить status/handoff с этой границей.

Инженерные проверки дополнения: первоначальный новый boundary test воспроизвёл отказ90s cap; после изменения429full Python PASS/3Windows skips,30focused Windows и22Linux PASS. Offline reader synthetic120event vector включает110warmup+10measurement и возвращает только10measurement sends без qualification;6retained90s schedules независимо проверены без изменения inputs/plan hashes. Логи/точные source snapshots/recipe/manifest/SHA сохранены local-only `experiment-data/functional/staged110-verification-20261028`, manifest SHA256 `4d5fd829261f9b502c9a321d202bf3bd7e9213f603b47a7ce35a23605273258d`. Hosted existing staged fixture переведён на110s при40rps/8VU; его результат и exact CI сверить перед новым пилотом. Локальных live runs в этой доработке0.

Initial PR43 head174be9d CI40660707033: Go/schema PASS, container job failed до staged fixture на `TestRunComposeLive: invalid deployment`. Из лога нельзя установить конкретный invalid field. Отдельно доказан deterministic test дефект fixture port selection: immediate close позволяет kernel повторить уже выбранный порт; девять дубликатов воспроизведены, затем helper удерживает listeners до выбора всего набора и закрывает их также при partial error. Focused race/весь Go suite/vet PASS; production validation/timeouts не ослаблены. Добавлена диагностика deployment options при повторном отказе. Это подтверждённый fixture defect, **не доказанная точная причина исторического CI**; после release перед Docker внешний port race по-прежнему возможен. Логи и snapshots: `experiment-data/functional/compose-fixture-ports-20261028`. Новый exact CI обязателен. Подготовленный ранее pilot plan f23dead… привязан к174be9d и не разрешает dispatch после изменения head: сохранить как неподтверждённый кандидат и перед запуском подготовить новый source freeze/план.

## Итог дополнения 28.10

PR43 merged4bf067c после exact222f24e CI40662657669: Go/schema/container SUCCESS. Hosted110s fixture `calibration_direct_3f7225a40a53`: actual3960/D0,990на каждую replica, independent audit PASS. Local CI log/metadata/recipe/manifest сохранены в `experiment-data/functional/staged110-ci-20261028`, manifest SHA256 `bc96a7861ec477f4b7cafdcdaf95f3c7007c8a9026de599330f00297ebde77be`. Это подтверждает wiring и функциональный replay, не стабильность110s при1500rps и не H2 precision. Initial174be9d failed run не переписан.

Новый prospective plan v2: `experiment-data/calibration/equal-direct-staged110-plan-20261028-v2/plan.json`, SHA256 `95bd439569bab7bf8ba23de1742e04408609af3890d7629374524a0af877f3a2`, source222f24e; policy SHA256 `ead003bb868dd6017b153956e57fdf00804e2d86ac55c55f2dbe12e36dd9d5a6`. Три1500rps/seeds1001–1003,30s connection450 +80s target warmup +30s measurement;535500planned events,7minHTTP/до45min с audits, прежние resources/SDK/image. Тот же5%rule, prospective bins80/90/100s.0runs started/execution_authorized=false; нужно новое подтверждение готовности ПК и fresh preflight. Верхнюю saturation point нового профиля/individual sweeps/headroom это не заменяет. Не запускать старый кандидатf23dead…; не менять завершённые90s runs.

## Engineering checkpoint

Builder/CLI/checker реализованы.418full Python tests PASS/3Windows skips,24focused Windows и24WSL PASS; logs/source/manifest/SHA в `experiment-data/functional/staged-warmup-verification-20261027`. Actual staged equal fixture использует уже собранный SDK:12rps connection30s→40rps measurement10s,4replicas,8VU. PR40 merged06d57da после exact4aa12ed CI40572701642 all3SUCCESS; merge CI40575966371 также SUCCESS. [Local90+30s группа](../development/t16-equal-direct-verification.md)1500/1550rps completed2/independent audits/cleanup PASS. Auxiliary last-three-bin stability прошла обе точки, но n1/rate/C_ref=null; main warmup/resource/precision/headroom qualifications не повышены. ПК освобождён, следующие measurements требуют новой readiness.
