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

## Engineering checkpoint

Builder/CLI/checker реализованы.418full Python tests PASS/3Windows skips,24focused Windows и24WSL PASS; logs/source/manifest/SHA в `experiment-data/functional/staged-warmup-verification-20261027`. Actual staged equal fixture использует уже собранный SDK:12rps connection30s→40rps measurement10s,4replicas,8VU. PR40 merged06d57da после exact4aa12ed CI40572701642 all3SUCCESS; merge CI40575966371 также SUCCESS. [Local90+30s группа](../development/t16-equal-direct-verification.md)1500/1550rps completed2/independent audits/cleanup PASS. Auxiliary last-three-bin stability прошла обе точки, но n1/rate/C_ref=null; main warmup/resource/precision/headroom qualifications не повышены. ПК освобождён, следующие measurements требуют новой readiness.
