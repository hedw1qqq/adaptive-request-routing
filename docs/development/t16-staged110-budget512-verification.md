# T16: три пробы 1500 rps с прогревом 110s и payload budget 512 MiB

28.10.2026. По отдельной готовности ПК выполнены ровно три новые пробы с seeds1001–1003. Все завершены, независимые raw audits прошли, ресурсы очищены. Это калибровочные наблюдения, **не окончательный C_ref и не сравнение алгоритмов**.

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

## Незакрытые критерии

C_ref=null. Верхняя saturation point в том же110s/512MiB профиле ещё не измерена; individual replica sweeps, generator/VU headroom, source/resource/precision prerequisites и matched pilot остаются открытыми. Main warmup90s не изменён этим auxiliary calibration. H2 absolute native error unknown, 5%non-inferiority claim недопустим. Formal E10 samples0; V08/complete eligibility/clean independent reproduction и согласование основной серии впереди. T15/T16/T17 и AC09/AC10 не закрыты.
