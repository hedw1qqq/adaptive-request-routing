# T16 — четыре равных direct-потока: реализация и smoke

26.10.2026, [ADR0061](../adr/0061-equal-direct-calibration.md), [scoped plan](../architecture/direct-equal-flow-plan.md). Автор подтвердил свободный ПК и разрешил ограниченные измерения. Main series не запускалась.

Актуально28.10: [четыре дополнительных повтора](t16-equal-direct-repeats.md) завершены/аудированы, получилось3raw-valid observations/rate. Однако1500/seed1002 не прошёл predeclared auxiliary warmup rule: p50spread25.8%>5%. Не повышать C_ref или90s warmup qualification по3measurement p99; точка сохранена, ПК освобождён. Ниже исторические этапы.

## Реализовано

`python -m scripts.calibration_equal --rate <aggregate-rps> --monotonic-k6-binary <retained-sdk>` переиспользует single-target lifecycle. Один scenario/producer epoch; target=`global work_index % 4`. Immutable mapping задаёт только replica-1–4:8080/v1/work, router отсутствует. Global summary не заменяется синтетическими per-target summaries; raw clients/physical attempts проверяются по ожидаемому target, каждый cohort вычисляется отдельно.

Default нового auxiliary CLI:10s measurement/0warmup,32VU, common replica CPU pool0–3/GOMAXPROCS1/512MiB на процесс, generator pool8–11/GOMAXPROCS4/2GiB, quota0 для обоих типов означает отсутствие CFS bandwidth limit. Это **preliminary profile**, не frozen main config. Он имеет ту же форму shared replica pool, что ResourcesConfig.Replica; dedicated CPU на replica не заявляется. Actual NanoCpus/CpuQuota/CpuPeriod, CPU set/memory/GOMAXPROCS сверяются before/after; JS и adapter inputs копируются и проверяются повторно. Full source/precision/resource-isolation/scientific qualification остаётся false.

Single-target CLI/defaults сохранены; новый `--replica-cpu-quota 0` и explicit generator quota0 позволяют исследовать профиль без bandwidth quota отдельно от старого quota1. Default replica quota1/generator quota2 не изменились. Старые stock/monotonic wrappers сохраняют plan endpoint; optional internal endpoint используется только explicit equal wrapper. Go/public routing/HTTP/schema contracts не менялись.

## Фактические проверки и ошибки

-407full Python tests PASS/3Windows skips перед последними bounded corrections;22final focused PASS после исправления source guard.280JS selfchecks PASS. Значения failed в stdout synthetic failure fixtures ожидаемы и не являются результатами нагрузки.
-Первый smoke `calibration_direct_92133d017bb7` завершил traffic/drain/cleanup, но status=failed: в late source guard обнаружена ошибка Path indexing. Она исправлена (`ROOT/path`), отдельный тест проверяет actual file read и отказ после изменения bytes. Эта попытка сохранена failed, не повышена до принятого результата.
-Второй smoke `calibration_direct_5846ff55e441` имеет status=observed/quality_verified=true/cleanup_verified=true. Controller v2 не нашёл `tests` при дочернем запуске audit; его status=failed сохранён. **Нагрузку не повторяли.** Отдельный fresh `python -m tests.equal_direct_check --input <run>` из repo root завершился exit0: hashes/raw stream/anchor/summary/IDs/classes/four physical streams/cohorts/source snapshots/settings/SDK reference и отсутствие owned resources проверены. Причина различия import environment дочернего launcher отдельно не установлена; будущим controller задавать cwd repo явно.

Исходники adapter — edb6890, source guard/explicit single-target quota —79d8f15; app image `sha256:4551f3a71a4b86c4d3d359fc9f2be609ec8b7dd8ec748c077dbe5b201847d441` из450165bb1dab1af8878599be1e46c955cc5ba57a; shared SDK SHA `aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14` переиспользован без rebuild. Source qualification всего приложения этим auxiliary adapter не устанавливается.

## Численные наблюдения принятого smoke

Input:40aggregate rps,10s,0warmup,8fixed VUs,seed1001, deterministic delay10ms/c4/Q64/256bytes, ресурсы выше. Global P=A=C400/D0; по100actual requests на каждую реплику. Measurement cohort [0s,10s) содержит399sends/successes,0errors: один actual send на конечной границе остаётся в global accounting, а не переносится внутрь measurement.

Full-call success p99=11.678649ms. Per-target measurement p99: replica-1=11.178989ms, replica-2=11.449415ms, replica-3=10.994265ms, replica-4=11.678649ms. Квантили не усреднялись и не складывались. Это низконагруженный functional observation, не оценка максимальной capacity, не сравнительный результат DAE и не confidence interval.

Local roots: `experiment-data/calibration/equal-direct-smoke-control-20261026`, `equal-direct-smoke-control-v2-20261026`, оба calibration_direct_<id>, `experiment-data/functional/equal-direct-verification-20261026`. Raw/manifests/SHA/plan/control/failed stdout-stderr сохранены; original fixture image tag восстановлен (`sha256:2790d9d7ad82f3211c2e858be8d8360336cbcc303bea423ede65faa36c630625`), ARR resources удалены. Independent backup=false по решению автора.

Local catalog `experiment-data/manifests/t16-equal-direct-20261026.json`:110files/1 637 240bytes, SHA `03bc1188320ef9ee23a198af4ea46f98b28c5cb2bbbf82d7353ba2d6f0f5f9a6`. Entries, run SHA256SUMS и captured source bytes перепроверены. Catalog включает обе failed/controller попытки, accepted raw, independent audit record и test log; полный binary/application source proof не подменяется этим каталогом.

Отдельно завершён fresh audit старого7th run97b9797e6d57:11250records PASS без новой нагрузки. Operator-stop control24.10 не переписан; старая18-run группа не объявляется completed.

## Две предварительные точки после smoke

На merged29ff804 выполнен заранее сохранённый план1000/1600aggregate rps,seed1001,10s warmup+10s measurement,512fixed VUs. Остальные ресурсы те же: общий replica pool0–3, generator8–11/GOMAXPROCS4, без CFS quota. Между точками независимый audit завершался до следующей нагрузки; обе проверки PASS. Global P=A=C52 000/D0; в runs соответственно20 000 и32 000requests, по5000/8000на каждую replica.

| Aggregate rps | Measurement sent / success / error | Success p50 ms | Success p95 ms | Success p99 ms | Errors | SLO violations |
|---|---|---|---|---|---|---|
| 1000 | 9999 / 9999 / 0 | 10.895186 | 11.351527 | 11.497934 | 0% | 0% |
| 1600 | 16000 / 15232 / 768 | 173.971027 | 179.165556 | 181.083294 | 4.8% | 100% |

Measurement cohort [10s,20s), including terminal completion after the window.9999actual sends первого measurement окна — наблюдаемый count, не доказательство ровно одного boundary event: последующая проверка27.10 обнаружила6actual sends с offset≥20s у1000rps и8у1600rps; они и warmup requests сохранены в global accounting. Quantiles — nearest rank из успешных full-call intervals; ошибки показаны отдельно. Goodput успешных запросов999.9/1523.2rps; он не означает выполнение latency SLO. На1600rps вся measurement cohort нарушила SLO100ms, включая768errors. Overload outcomes сохранены, не являются дефектом accounting и не повторялись автоматически.

Run IDs: `calibration_direct_72a0d9dc62a9` и `calibration_direct_357a8cdd6f95`. Control/plan/driver/audit streams: `experiment-data/calibration/equal-direct-two-point-control-20261026`. Статус completed2, alias restoration и independent live cleanup подтверждены. All adapter source hashes сохранились. Source/precision/isolation/headroom/final-resource qualification не повышалась.

Primary export `experiment-data/analysis/equal-direct-two-point-v2-20261026`: analysis.json/data.csv/PNG/SVG/recipe/SHA256SUMS. V2 показывает только точки без интерполяции между ними; первоначальный export с guide lines сохранён отдельно. Оба PNG просмотрены. Export сверяет independently audited reports/raw hashes и late guards; не усредняет p99 и не строит CI. Local catalog `experiment-data/manifests/t16-equal-direct-two-point-20261026.json`:131files/86 758 409bytes, SHA `03ba70a0275201635d29a0183b1b86676fe6f23accf6dd670c3a36ece1daeb84`; содержит оба raw runs, control, exports и отдельную functional CI-fixture проверку. Все entries перепроверены.

На этой исторической точке было по одному repeat на rate с pass/fail gap60%. Это не C_ref и не подтверждение стационарности/достаточного прогрева. Данные старого quota1 профиля сюда не объединены. Последующая промежуточная группа описана ниже.

## Промежуточная группа и сводный export — проверено 27.10.2026

Автор разрешил именно три предварительные точки1400/1500/1550aggregate rps. План сохранён26.10 до нагрузки: `experiment-data/calibration/equal-direct-intermediate-control-20261026`. Общие inputs совпадают с двухточечной группой:10s warmup+10s measurement,512fixed VUs,seed1001, тот же app image/SDK/daemon и CPU pools/no quota. Calibration baseline3490369; текущий при подготовке commitbbc5565 изменял main settings/resource reader, а не measured app.14adapter/validator/helper hashes и snapshots сохранены; независимая проверка после группы подтвердила неизменность. Между нагрузками выполнялся полный независимый audit, параллельных локальных builds/analysis не было.

| Aggregate rps | Run suffix | Global P=A=C / drops | Measurement sent / success / error | Success p50 / p95 / p99 ms | Errors | SLO violations |
|---|---|---|---|---|---|---|
| 1400 | 674547b03558 | 28000 / 0 | 14000 / 14000 / 0 | 11.023307 / 11.295400 / 11.403316 | 0% | 0% |
| 1500 | c47467629b84 | 30000 / 0 | 15000 / 15000 / 0 | 45.953504 / 81.145432 / 88.792269 | 0% | 0% |
| 1550 | 4686f667ad3f | 31000 / 0 | 15500 / 15362 / 138 | 171.610939 / 177.128666 / 179.024967 | 0.890323% | 100% |

Полные IDs имеют префикс `calibration_direct_`. Global P=A=C89,000/D0; каждая replica получила ровно четверть global requests. Measurement cohort и quantiles определены как в предыдущей группе.138errors на1550 — queue_full, сохранены в raw. Успешный goodput1400/1500/1536.2rps не означает SLO-goodput. Все три independent audits завершились exit0; controller completed3/alias_restored=true. Независимый live cleanup27.10 подтвердил отсутствие controller/auditor/k6/owned containers/networks и исходный fixture alias; unrelated Docker resources не изменялись. ПК освобождён, следующие нагрузки требуют новой readiness.

Совместный export пяти точек `experiment-data/analysis/equal-direct-intermediate-20261026` проверяет report/raw hashes, совпадение общих inputs и source hashes между группами. Acquisition order1000,1600,1400,1500,1550 сохранён; на графике точки отсортированы по offered rate. CSV/analysis.json/PNG/SVG/recipe/SHA256SUMS сохранены; PNG просмотрен. График показывает p50/p95/p99, errors/SLO violations и successful goodput без интерполяции измерений. Квантили разных прогонов не усредняются, CI не строится.

Наблюдаемый pass1500/fail1550 даёт gap(1550−1500)/1500=3.33%, но это **не квалифицированная граница и не C_ref**: n1/rate, длительность/прогрев/headroom ещё не приняты. Не использовать результаты для H1/H2/H3. Перенос на router/main profile не доказан. Local catalog `experiment-data/manifests/t16-equal-direct-intermediate-20261027.json`:176files/147,598,171bytes, SHA `4f1094e36eaf6a1e13a394a7b9fde61ca9478df49acbaca72f3596de8556439d`; entries перепроверены. Каталог ссылается на неизменённый предыдущий131-file catalog. Raw остаются вне Git; independent backup=false.

## Диагностика прогрева27.10

Offline one-second send cohorts из тех же hashed raw сохранены в `experiment-data/analysis/equal-direct-window-diagnostic-20261027`: bins.csv/analysis.json/recipe/SHA, figure PNG/SVG/manifest/SHA. Использован existing nearest_rank; completion после bin включается, p99 bins не усредняются. PNG просмотрен. Raw/report hashes сверены с первоначальным export и не изменялись; новых запросов к стенду нет.

У1500rps median первой/последней секунды measurement=75.327905/21.459745ms, range[21.459745,75.327905]ms. Следовательно, эта measurement cohort не подтверждает установившийся режим; причина transient этим наблюдением не доказана. У1000/1400rps соответствующие ranges[10.865823,10.920109]/[11.011569,11.049532]ms. Формальный критерий трёх10s warmup bins нельзя заменять этими1s diagnostics. Outside [0s,20s) находятся6/8/6/8/8actual sends соответственно1000/1400/1500/1550/1600rps; все остаются в raw/global accounting, а не переносятся в measurement.

Для следующей группы выбран [explicit staged warmup](../architecture/direct-calibration-warmup-plan.md):30s connection при450rps,60s при target1500/1550, затем30s measurement. Это новый timing profile, старые quantiles с ним не объединять. Реализация, hosted fixture и фактическая группа описаны ниже; до её запуска отдельно получена readiness автора.

## Staged90+30s — фактическая группа27.10

PR40 merged06d57da после exact4aa12ed CI40572701642:go/schemas/container-functional SUCCESS, включая actual staged equal fixture и independent replay. Merge CI40575966371 на06d57da также SUCCESS. Local418Python tests/3Windows skips и24Windows+24WSL focused PASS; новый checker повторно принял старый400-event single-stage raw без изменения hashes. Прежние CLI defaults/100k budget сохранены, новый connection-rate opt-in ограничен200kplanned events,128MiBstdout и остальными прежними bounds.

Автор подтвердил ПК свободным для двух заранее подготовленных points. Plan `experiment-data/calibration/equal-direct-staged-plan-20261027/plan.json`, SHA `91ce21b93be1a93e7d2baa6207cb3a966a59f5594c636214c855d9a11decf774`:1500/1550rps,seed1001,450rps connection30s+target60s warmup+measurement30s,512VU, прежние CPU pools/no quota/app image/SDK.15source snapshots и controller SHA frozen. Нагрузка выполнялась на committed4aa12ed после green CI; local checkout переключён на main только после completed2/cleanup/source checks и сохранения catalog. Raw source history не переписана.

| Target aggregate rps | Run suffix | Global P=A=C / drops | Measurement sent / success / error | Success p50 / p95 / p99 ms | Errors | SLO violations |
|---|---|---|---|---|---|---|
| 1500 | 9ef330ea160d | 148500 / 0 | 45000 / 45000 / 0 | 11.069576 / 21.672832 / 33.611134 | 0% | 0% |
| 1550 | 103ffa6f0943 | 153000 / 0 | 46500 / 46011 / 489 | 172.107710 / 177.635479 / 179.633705 | 1.051613% | 100% |

Полные IDs начинаются `calibration_direct_`. Global301,500requests, D0; все489measurement errors — queue_full. Successful measurement goodput1500/1533.7rps, второй goodput/offered≈.989484. Низкая точка проходит наблюдаемые SLO criteria, высокая нарушает latency/error/goodput criteria. Это n1/rate; observed gap3.33% не квалифицирует C_ref. Разницу с прежними10+10s нельзя приписывать только прогреву: это отдельные runs с другим timing/startup profile, без causal contrast.

До новых данных сохранён `analysis-policy.json`, SHA `2d62bb5e08b09791b868fbb0196f3e6b281318489a66bdb55d06c15ce346f8ba`: последние три warmup send cohorts [60,70),[70,80),[80,90)s; relative spread=(max−min)/median трёх bin values, threshold.05 отдельно для successful cohort goodput и success p50. Missing median/zero denominator → UNKNOWN. Per-replica visits/success/errors также сохранены. Observed aggregate p50 spread0.680407%/0.015051%, goodput spread0%/0.097784%: обе точки проходят именно этот auxiliary diagnostic. Это не квалификация main warmup для всех policies/scenarios и не независимые статистические повторы.

Control `experiment-data/calibration/equal-direct-staged-control-20261027`:completed2, оба independent audits exit0, alias_restored=true. Independent live cleanup подтвердил отсутствие owned controller/auditor/k6/containers/networks, исходный fixture tag2790d9d восстановлен,15source hashes unchanged. ПК освобождён; дальнейшая нагрузка только после новой readiness. Исходные reports/raw/manifests/SHA не менялись при offline анализе.

Export `experiment-data/analysis/equal-direct-staged-20261027`:results.json/measurement.csv/warmup-bins.csv/recipe/policy/manifest/SHA. Primary PNG/SVG — `figure-v2/staged.*`; PNG просмотрен, первая версия сохранена. Квантили целого measurement cohort сверены с fresh report, p99 bins не усреднялись, CI/algorithm comparison нет. Local catalog `experiment-data/manifests/t16-equal-direct-staged-20261027.json`:168files/500,719,971bytes, SHA `9ab3f2b4c1feabd79a0d11743b8479571d68bda89538c3caee9d20cfd5f5c5ed`; все entries перепроверены, ссылка на предыдущий176-file catalog сохранена. Independent backup=false.

## Остаток T16

C_ref=null. Далее individual sweeps и aggregate repeats в том же полном timing/resource profile, три повтора и устойчивый pass/fail bracket≤5%, generator1.5λ_max/headroom/VU, router/instrumentation overhead, matched pilot и accuracy/alignment gates. [ADR0062](../adr/0062-compose-cpu-bandwidth-requests.md) реализовал main created HostConfig bandwidth readback: PR38 merged2760382 после exactbbc5565 CI40396590878/go+schemas+container-functional SUCCESS. Это не full runtime enforcement/coverage qualification. До остальных checks переносить observed rate в frozen reference capacity нельзя. T15/T16/T17 остаются открыты; native H2 error bound=null. Согласованная staged-группа завершена, новых нагрузок после неё нет.
