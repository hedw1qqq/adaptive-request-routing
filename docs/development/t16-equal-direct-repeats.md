# T16: повторы staged equal-direct, 28.10.2026

Следующая инженерная доработка — [поддержка отдельного110s staged profile](../architecture/direct-calibration-warmup-plan.md#дополнение-2810-возможность-отдельного-110s-пилота). Упоминание CLI bound90s в свидетельствах ниже относится к frozen execution39c7969; новые возможности не меняют те runs, их окна или отрицательный результат.

По отдельной готовности ПК выполнены ровно4заранее заданных jobs, без retries:1550/1002,1500/1002,1500/1003,1550/1003. Вместе с предыдущими seed1001 это3raw-valid наблюдения на rate, **не3qualified calibration repeats**. Main series и formal E10 не запускались.

## Исполнение и неизменность

План `experiment-data/calibration/equal-direct-repeat-plan-20261028/plan.json`, SHA256 `d0546c293539a552a2e604df71bf462e3513ac102a1ae301cc91ad5bbd72fe60`. До dispatch: source39c7969, exact PR41 CI40586592885 all3SUCCESS/mergeab7d82d,15source snapshots/controller/policy/SDK/image/daemon/free-space checks. Readiness относится только к этим4jobs; новые loads требуют нового ответа автора.

Профиль прежний: aggregate rate1500/1550;30s connection450rps +60s target warmup +30s measurement;512VU,4replicas в shared CPU pool0–3/GOMAXPROCS1/512MiB каждая, generator8–11/GOMAXPROCS4/2GiB, bandwidth quota0. Нет router, нет dedicated core на replica. App image4551f3a… из450165bb…, shared SDKaa0f0e97… переиспользованы без rebuild. Это profile-specific observations на Windows/WSL/Docker Desktop, не hardware-independent capacity.

Новая группа: global P=A=C603,000/D0, четыре independent raw audits exit0, expected target totals37,125/38,250 на каждую replica. Вместе с двумя старыми staged runs global904,500/D0. Measurement counts основаны на actual sends в [90,120)s с поздними completions, поэтому±1 относительно номинального phase count не является global drop. Пул запросов для p99 не строится.

Controller `experiment-data/calibration/equal-direct-repeat-control-20261028` завершён completed/4runs/alias_restored=true. Independent cleanup27.10.2026 22:22:26UTC: owned controller/auditor/k6/containers/networks отсутствуют, original fixture alias2790d9d7… восстановлен,15source hashes unchanged. ПК освобождён примерно через32минуты после dispatch; дальше только offline analysis с пониженным CPU priority. Текущий main обновлён после закрытия группы; во время измерений frozen checkout39c7969 не менялся.

## Отдельные measurement observations

| Aggregate rps | Seed | Run suffix | Sent | Success | Errors | Success full-call p99, ms | Auxiliary warmup |
|---|---|---|---:|---:|---:|---:|---|
|1500|1001|9ef330ea160d|45000|45000|0|33.611134|PASS|
|1500|1002|4e10c215b2db|45001|45001|0|22.930720|**FAIL**|
|1500|1003|493840296f87|45000|45000|0|28.144038|PASS|
|1550|1001|103ffa6f0943|46500|46011|489|179.633705|PASS|
|1550|1002|fe8acd8c2c6a|46499|45871|628|182.004040|PASS|
|1550|1003|b13506104c0c|46499|45907|592|180.689314|PASS|

Новые1550errors=1.350567%/1.273146%; ранее1.051613%. Success goodput новых1550=1529.033333/1530.233333rps. Все1550measurement cohorts имеют100%SLO violations при100ms;1500имеют0. Эти числа описывают сохранённые runs, не ranking routing algorithms.

## Отрицательная проверка стабильности

Применён неизменный auxiliary policy SHA256 `2d62bb5e08b09791b868fbb0196f3e6b281318489a66bdb55d06c15ce346f8ba`, зафиксированный до первых двух staged runs и скопированный до новой группы. Для каждого rate: последние три10s warmup cohorts [60,70),[70,80),[80,90); отдельно goodput и successful p50, spread=(max−min)/median≤.05. Zero/missing reference даёт UNKNOWN.

У1500/seed1002 p50=14.765396,14.518814,11.018308ms: spread25.808499%, порог5%не пройден. Goodput1499.9/1500.1/1499.9rps стабилен: spread0.013334%. У1500/seed1003 p50spread4.810398% проходит; остальные четыре runs также проходят auxiliary rule. **5из6PASS не заменяют3qualified healthy repeats.** Raw integrity PASS не означает warmup PASS. По этим данным достаточность фиксированного90s warmup около границы не подтверждена; причина transient не установлена.

Не менять правило после просмотра данных, не исключать неудобную точку и не переносить measurement window задним числом. Новый профиль прогрева проверять отдельным заранее заданным пилотом. V01 `status=calculated` означает повторный расчёт raw, а не прохождение этого внешнего stability diagnostic; failed point остаётся на описательном графике и в CSV.

## Артефакты и граница вывода

Raw — локально вне Git, каждый tree с manifest/SHA256SUMS; все6trees повторно rehashed до/после auxiliary calculation. `experiment-data/analysis/equal-direct-repeat-20261028` содержит predeclared policy, recipe, measurement.csv, warmup-bins.csv, results/manifest/SHA. Whole measurement quantiles сверены по retained clients, guards обоих controls сохранены. Данные прежнего10+10s профиля не добавлены.

Fresh штатный6run `analysis calibrations` завершён с BelowNormal CPU priority: normal raw/plan/producer/client/physical/report replay и late guards PASS. Artifact `experiment-data/analysis/v01-repeat-20261028`,27,613bytes, analysis SHA256 `033f10de580328be3084a1f8fff3b765fa8a22206fb7d6c2a6f9c6f6c9e031de`. Figures `experiment-data/analysis/v01-repeat-figures-20261028`,269,447bytes; catalog SHA256 `8a6b1567ea5094437a74cf68fcea76b1d113c9918ab0252273bdbb6931bf0cbc`. Штатные verify/verify-figures PASS/storage-only. Все6points в одной controlled series, p99/error markers без усреднения или CI; PNG просмотрен, data label явно указывает AUX WARMUP FAIL1500/1002. V08 остаётся not_implemented.

Combined local catalog `experiment-data/manifests/t16-equal-direct-repeats-20261028.json`:256files/1,000,118,632bytes, SHA256 `7d6e74ba5335fa3fe48f130934569ff6ca1329fdcc82a5315630d41cbc2f5fe9`, все entries rehashed. Старые два raw trees доступны по previous catalog9ab3f2b4…; SDK не дублировался. Frozen scripts/requirements/replay log сохранены в `experiment-data/analysis/equal-direct-repeat-provenance-20261028`. Независимый backup=false по решению автора; внешнего хранилища не создавалось.

Дополнительная **ретроспективная sensitivity**, `experiment-data/analysis/warmup-sensitivity-20261028`, manifest SHA256 `1ed85fe8f562b06a84fe6f58fdd4b5da3980b3f6f5f2f23001a1824858afd65f`: по тем же clients более поздние тройки bins80/90/100 и90/100/110 удовлетворяют неизменному5%rule во всех6runs. Эти окна выбраны после просмотра pilot transient; они частично относятся к исходному measurement. Это не новые warmup trials, исходный90sFAIL не изменён. Будущий110s/120s profile требует нового плана и fresh runs, включая отсутствующий measurement tail; текущий CLI warmup bound90s автоматически не изменялся.

Final C_ref=null. Нужны достаточный warmup, individual replica sweeps в выбранном профиле, generator/VU headroom, resource/source/precision checks и matched pilot. Native H2 absolute error остаётся unknown;5%non-inferiority claim недопустим. Formal E10 не проводился; confirmatory budget отдельно, main freeze не выполнен. T15/T16/T17 остаются In Progress.
