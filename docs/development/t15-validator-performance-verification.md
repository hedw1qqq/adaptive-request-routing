# T15/T16 — чтение схем при offline audit

27.10.2026. Причина работы: независимые audits предварительной calibration-группы занимали существенно больше времени, чем20s HTTP-нагрузки. После завершения группы выполнен ограниченный offline profile по performance-profiler, без новых запросов к стенду.

## Наблюдение и изменение

Baseline8b91982: validate_document на каждом событии открывал и декодировал schema JSON заново. Reference registry уже имел process cache. cProfile на первых1000client-events из retained run `calibration_direct_c47467629b84`, WSL Python3.12.1:

| Показатель одного instrumented sample | До | После |
|---|---|---|
| Время schema+semantic validation1000events | 3.038516s | 0.551242s |
| Path.read_text calls, включая cold registry | 1040 | 41 |
| Cumulative read_text time | 2.462s | 0.090s |

В scripts.validate_contracts добавлен private LRU parsed-schema cache(max64, текущих schema files40), key=(root,name). Validator создаётся для каждого вызова; finite_tree, полный iter_errors и cross-field checks выполняются каждый раз. Records, decisions и результаты валидации не кэшируются. Порядок ошибок/формулы/cohorts/raw не изменены. Схемы считаются неизменяемыми inputs на время audit, как уже cached reference registry; после изменения схем запускать новый процесс. Live schema reload не поддерживается. Ограничение64 задаёт верхнюю границу cache entries; это не disk cache и не замена source/hash guards.

Test regression до исправления воспроизвёл100повторных чтений после warmup. Новые tests проверяют отсутствие повторного I/O, отклонение изменённых объектов/schema violations/nonfinite/cross-field errors, изоляцию root и перечитывание изменённой схемы новым процессом. Windows subprocess фиксирует UTF-8 явно. Existing schema inventory/ref/semantic suites сохраняются.

## Фактическое evidence

`experiment-data/functional/validator-profile-20261027`: baseline/after .prof/.txt/.json и recipes, fresh audit stdout/metadata. Input SHA `d193ebfba6d5aef777537f71a665e43defa27dcd02853e82a24b479c6d742d56`; validator before SHA `3e5cd8f5a8965824cd8dbe57b2295a635719ffe3288e87ccd07acc7cf89a9930`, after `9a4e520061d268a53a346806bf223ba41b13a385b3c1f7c5304e9b46782851ad`.

Fresh `tests.equal_direct_check` на всех30,000events того же retained run: PASS,33.688810s, report SHA `4272b4a7837b85d8ac56123cebaac19619b5aa0dff1fce56dfa5fac4339a0f30` совпал, hashes всех исходных files до/после совпали. Старый control/report не переписаны, source snapshots той measurement-группы содержат прежний validator. Re-audit — новое отдельное evidence, не подмена source history.

Полный Python suite:416tests PASS/3Windows skips; WSL focused schema/contracts/equal-direct:27PASS. Логи, before/after validator bytes, regression test, manifest и SHA256SUMS сохранены вместе с profile. PR39 merged5ff54e1 после exactc546876 CI40503287354:go/schemas/container-functional все SUCCESS; merge CI40570941660 проверяется отдельно. Локальный PASS не заменяет CI.

Это один before/after instrumented sample, не оценка всей серии и не benchmark алгоритмов. Время зависит от cache состояния host/DrvFs и profiler overhead; полного baseline whole-audit тайминга для причинного сравнения нет. Надёжное инженерное свидетельство — устранение per-event file opens и сохранение валидации. C_ref/accuracy/host isolation/scientific eligibility не повышаются.
