# T16: пробы 1500 и 1550 rps с прогревом 110s и payload budget 512 MiB

28.10.2026. Первая отдельная группа: три новые пробы1500rps с seeds1001–1003. Вторая группа1550rps и её новая readiness описаны ниже. Все завершены, независимые raw audits прошли, ресурсы очищены. Это калибровочные наблюдения, **не окончательный C_ref и не сравнение алгоритмов**.

## План и исполнение

План `experiment-data/calibration/equal-direct-staged110-budget512-plan-20261028/plan.json`, SHA256 `ec454d000e0d44dfda2fe40f3c95f3afe5c3f5e24c72cd516a245416dd2b663f`. Readiness: call_d43eebc4263745ecb6d2362989767608, только эта группа после CI. Source checkout `26f0e554119cb0b6924956ceb055b8b28b775dc9` сохранялся до завершения измерений, аудитов и экспорта. PR44 merged `7e74e0ef64774f85fe7059348d9b8532138a8ae4` после exact CI40669985670: Go/schema/container SUCCESS, полный Python suite437tests PASS. Merge CI40673104795 также SUCCESS. Независимого внешнего reviewer не было, выполнена self-review.

Fresh preflight сверил15source hashes/controller/policy/SDK/image/daemon/free space/отсутствие оставшихся ресурсов. Общий профиль:450rps connection30s, затем1500rps target warmup80s и measurement30s; полный warmup110s, measurement send cohort [110,140)s с поздними completions. N4, deterministic delay10ms, c4/Q64/256bytes, work_index%4. Router отсутствует. Replicas делят CPUs0–3, GOMAXPROCS1/512MiB каждая; generator CPUs8–11/GOMAXPROCS4/2GiB/512VU, bandwidth quotas0. Это shared pool, не выделенное ядро каждой реплике.

SDKaa0f0e97… и app image4551f3a… из450165bb… переиспользованы с явной provenance, без rebuild. Payload budget512MiB задан заранее; stdout128MiB/event200k не увеличивались. Полный payload оценён с запасом по retained failed capture; никакого reseal той попытки не выполнялось. После первого успешного аудита запускалась следующая проба, без retries и дополнительных jobs.

Global P=A=C=535500, dropped_iterations=0. Каждый run имеет178500actual/terminal, по44625на каждую replica. Controller завершён completed/3runs/alias_restored=true. Его последнее сохранение control.json —13:59MSK (filesystem metadata, не измеритель latency); независимая проверка очистки записана17:06MSK. Она подтвердила отсутствие controller/auditors/owned containers/networks, original fixture alias2790d9d7… и15source hashes unchanged. Новая нагрузка не запускается без новой готовности ПК.

## Измерительные окна

В каждом окне45000sent/45000success, errors=0, goodput1500rps, SLO violations при100ms=0. Квантили рассчитаны по успешным full-call durations каждого run отдельно. Native HTTP не подменяет full-call и не получает precision qualification.

| Seed | Run suffix | p50, ms | p95, ms | p99, ms | Auxiliary p50 spread, % |
|---|---|---:|---:|---:|---:|
|1001|e0eb6008bfa9|10.792882|13.311824|21.162204|0.842650|
|1002|04f38ee9eb6a|10.963092|19.884402|22.960677|3.646470|
|1003|11b4bc16bd6d|10.979693|20.025691|23.614331|1.007855|

## Проверка прогрева

Policy SHA256 `ead003bb868dd6017b153956e57fdf00804e2d86ac55c55f2dbe12e36dd9d5a6` скопирован без изменения из prospective110s плана. Последние три10s send cohorts [80,90),[90,100),[100,110); отдельно successful goodput и successful full-call p50. Spread=(max−min)/median≤.05; missing/zero reference даёт UNKNOWN. Goodput spread0.006667%/0%/0%, p50spread указан в таблице: **auxiliary aggregate stability PASS3/3**. Per-replica bins/visits/success/errors сохранены отдельно; это не утверждение main warmup qualification для всех policies.

Правило и окна не менялись после данных. Исходный90s FAIL1500/1002 (25.808499%>5%) сохранён; [попытка66172… с ошибкой manifest](../architecture/direct-calibration-warmup-plan.md#ограниченный-пилот-110s-остановка-по-бюджету-raw) остаётся failed/unsealed. Эти источники не объединены с тремя новыми наблюдениями. Причинный эффект увеличения warmup по этому сравнению не оценивается.

## Артефакты и воспроизводимость

Каждый raw tree имеет primary manifest/SHA256SUMS и independent audit exit0. `experiment-data/analysis/equal-direct-staged110-budget512-20261028` содержит policy, recipe, measurement.csv, warmup-bins.csv, results/manifest/SHA; все три raw trees повторно проверены до/после расчёта. Whole measurement quantiles сверены с retained clients, источник analysis/cohorts.py проверен по policy hash.

Штатный `analysis calibrations` повторно проверил raw/plan/producer/client/physical/report/source guards. Artifact `experiment-data/analysis/v01-staged110-budget512-20261028`:20379bytes, analysis SHA256 `1e6e1d2455798df36c41a8244645d4ededffa571b94660f727d59c1a1c9a9fb2`. Все три calculated rows принадлежат одному controlled series aba68232… и совпадают с auxiliary measurement values. Это вычислительная проверка, не scientific eligibility.

Figures `experiment-data/analysis/v01-staged110-budget512-figures-20261028`:265132bytes, catalog SHA256 `ea68699e5dcdccb272da233fb191274725996ba0281cc0d563367cbacb9f2fbe`. V01 PNG просмотрен; сохранены SVG/CSV и явная подпись AUX PASS3/3/C_ref UNQUALIFIED. Отдельные p99 markers, без interpolation/pooled p99/CI. Одинаковые goodput/error markers перекрываются, поскольку значения совпадают. Verify/verify-figures PASS относятся к storage integrity. Офлайн-расчёты выполнены с BelowNormal CPU priority, без HTTP-нагрузки.

Общий local catalog `experiment-data/manifests/t16-staged110-budget512-20261028.json`:223files/886304662bytes, SHA256 `b43c2aadf0fe624b496a7a0868baa4fafe07821319f2c50e146ff9c65c13fe73`; все entries повторно rehashed. Включены raw/control/план/preflight/recipes/locks/CI logs/auxiliary и normal exports. SDK хранится как shared dependency по SHA, старые90s и failed catalogs связаны отдельными references. Raw/exports исключены из Git; independent backup=false по решению автора.

## Верхняя точка 1550 rps: три новые пробы

Выполнены ровно три дополнительно разрешённые пробы: readiness call_a2d603fc51584adbb409796cd2ddc9c3 «ПК свободен для трёх проб1550rps». План `experiment-data/calibration/equal-direct-upper1550-110s512-plan-20261028/plan.json`, SHA256 `efadaea2baa8111db26c48374a883aa5f2cd18bf7c0e02cc30146ab547e5a3dd`. Fresh preflight повторно проверил exact26f0e55/CI44/merge44,15source hashes, SDK/image/daemon/free space/отсутствие leftovers. Профиль совпадает с1500rps кроме целевой интенсивности:450rps30s +1550rps80s warmup +30s measurement,512VU/512MiB raw. Старт около18:13MSK, controller/audits завершены около18:43; auxiliary analysis и повторная проверка каталога завершены около18:45. Это время организации группы, не latency measurement.

Каждый run:184000planned=actual=terminal, по46000на реплику; группа552000/D0. Три независимых raw audits exit0, cleanup/alias restoration/source15unchanged PASS. Последний controllerPID9305 и auditor13530 завершились, проверка owned containers/networks отрицательная; посторонние ресурсы не менялись. Новых запусков и retries нет.

| Seed | Run suffix | Sent в [110,140)s | Success | Errors | Error, % | Goodput, rps | p50, ms | p95, ms | p99, ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
|1001|e97eaed59f24|46497|45871|626|1.346323|1529.033333|172.714408|178.576003|189.427289|
|1002|59a696d0a7bd|46501|45810|691|1.485990|1527.000000|172.944392|178.928445|190.590795|
|1003|e23d5ff9564f|46495|44308|2187|4.703732|1476.933333|179.370300|196.401237|217.174144|

Все ошибки — queue_full; SLO violations при100ms=100% в каждом measurement cohort. Число sends чуть отличается от46500 из-за границ actual-send окна, при global D0 это не пропуски генератора. Поздние completions сохранены; p99 отдельно по успешным full calls каждого run, без среднего p99.

Та же предзаданная policy ead003bb…/bins[80,90),[90,100),[100,110) дала auxiliary aggregate stability PASS3/3. Goodput spreads0.248123/0.333595/0.895543%, p50spreads0.438049/0.269434/1.180396%; критерий≤5% не менялся. Различие третьей measurement точки сохранено, не исключено и не объявлено эффектом seed. Проверка предшествующих окон не гарантирует стационарность всего measurement.

У обеих групп одинаковые common inputs/source commit/source hashes: шесть отдельных наблюдений,1087500global requests/D0,1500pass3/3 и1550fail3/3 по100ms SLO; шаг относительно нижней точки50/1500=3.33%. Это наблюдаемый SLO bracket для четырёх concurrent direct flows в данном профиле, **не физическая capacity и не окончательный C_ref**. Policies здесь не сравнивались.

Raw trees имеют primary manifests/SHA256SUMS. `experiment-data/analysis/equal-direct-upper1550-110s512-20261028` содержит policy/recipe/results/measurement.csv/warmup-bins.csv/manifest/SHA. Whole-window quantiles/counts повторно сверены с retained clients; все три raw inventories проверены до/после auxiliary расчёта. Raw roots не изменены. Local catalog `experiment-data/manifests/t16-upper1550-110s512-20261028.json`:195files/918840709bytes, SHA256 `ecb98681aacefb39550cedadfa4fa7509b33d28786d69aee4cca8bac51d1a50b`; sharedSDK и предыдущий lower catalog связаны hashes без дублирования. Первоначальный recipe записал каталог/sidecar, затем postcheck завершился TypeError в обращении к Path; каталог и raw не переписывались. Отдельный `upper1550-110s512-catalog-verify-20261028.py` повторно проверил195/195sizes/hashes и sidecar; receipt `.verification.json`/SHA сохранён рядом. Это исправление офлайн-проверки, не изменение результатов.

Штатный normal six-run CLI replay теперь завершён: [evidence/runtime/артефакты](t16-e10-collector-verification.md#offline-v01-завершение-шести-сохранённых-проб). Первый offline attempt остановлен timeout1800s без publication;282raw files unchanged. Повтор из committed frozen runtime275bcae с operational limit5400s завершил calibrations/verify/figures/verify-figures exit0.6rows, одна controlled series, quantiles/counts совпали с auxiliary; PNG просмотрен, SVG/CSV/storage checks PASS. Analysis SHA25611e6fbb7986c366058565c9daf2b8f32d7f6623e68cc48df924aeba05c8d3d1c; figures catalog0027779ea144066cd760547f50c1053dda1ad3e074fe22e1696093b989df4cb9. H1/H2/H3/source/precision/capacity/science flags остались false. Новой HTTP-нагрузки не было, ПК свободен, independent backup=false.

## Незакрытые критерии

C_ref=null. Верхняя1550rps точка того же110s/512MiB профиля измерена и SLOfail3/3; individual replica sweeps, generator/VU headroom, source/resource/precision prerequisites и matched pilot остаются открытыми. Main warmup90s не изменён этим auxiliary calibration. H2 absolute native error unknown, 5%non-inferiority claim недопустим. Formal E10 samples0; V08/complete eligibility/clean independent reproduction и согласование основной серии впереди. T15/T16/T17 и AC09/AC10 не закрыты.
