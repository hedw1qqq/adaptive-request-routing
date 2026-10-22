# T16 — прямые предварительные измерения

Автор22.10.2026 выбрал текущий Windows/WSL/Docker Desktop и локальный experiment-data вне Git. [Scoped plan](../architecture/calibration-plan.md). `scripts.calibration_direct` измеряет одну replica без router; не запускает main, не выбирает окончательную C_ref и не подтверждает native accuracy.

## Команда

Из корня, после установки pinned analysis dependencies и сборки существующего functional image:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.calibration_direct --replica replica-1 --rate 200 --seconds 20 --warmup 10 --vus 32 --seed 1001 --replica-cpus 0 --generator-cpus 8-11
```

Образ `adaptive-request-routing-functional:fixture` получается существующим `python -m scripts.compose_functional` (T18 уже проверил build). Adapter сохраняет actual image ID; mutable tag/observed git commit не source attestation. Formal calibration перед main должна иметь существующие build/source evidence, а не полагаться на tag.

Replica: explicit c4/Q64, delay deterministic10ms,256bytes, seed; guest CPU set, quota1CPU/GOMAXPROCS1,512MiB. Generator: pinned k6 v2.3.0/workload.mjs, quota2CPU,2GiB, preallocated=max VUs, непересекающийся guest CPU set. Inputs проверяются до создания каталога/контейнеров: replica1–4, rate1–4000, measurement10–120s, warmup0–90s, total target≤100000requests, VU1–2048, uint64seed, существующие непересекающиеся guest CPU IDs. Это bounds инструмента, не доказанный рабочий диапазон.

Новый каталог `experiment-data/calibration/calibration_direct_<nonce>` содержит inputs/plan/override/resolved Compose, owner/source observation, selected daemon environment, actual settings и runtime before/after, original k6/replica streams, client JSONL, summary, report, manifest и SHA256SUMS. Cleanup удаляет только exact fresh owned project; failure/timeout streams сохраняются и ошибка возвращается. `quality_verified` проверяет data accounting/physical completeness/pacing, а не пригодность hardware/precision. Ordinary overload остаётся исходом, не автоматически invalid; отсутствие physical записи для success/полученного server rejection — противоречие.

Проверка файла по SHA и file manifest — storage integrity. Этот отдельный direct observation не имеет canonical owned-run execution receipt; не передавать его в verify_run/seal как будто это router experiment. Router rows не создаются. Strict existing retention не ослаблен. Каталог на том же ПК — не independent backup.

## Фактический первый probe22.10

`experiment-data/calibration/calibration_direct_e92da74a3070`:200rps,10s warmup+20s measurement,32VUs, seed1001. Global6000sent=6000terminal=6000iterations,0drops; measurement4000sent/4000success,0errors/0SLO violations. Cohort goodput200rps; full-call nearest-rank p50=11ms,p95=11ms,p99=12ms (Date.now representation, native absolute error unknown). Raw/manifest hashes и отсутствие owned containers/networks отдельно проверены. Report SHA `f1f6a81c4a44b3dceedfcf6cfc658bc745255d809934b52db6ab2f63fbc87e73`. После probe сохранён fresh Windows/WSL host observation с собственными SHA, phase=after_first_direct_probe; это не retroactive before-run monitoring.

Actual Docker settings: replica quota1e9NanoCPUs/cpuset0/memory536870912; generator2e9/cpuset8–11/memory2147483648. Guest affinity/limits не означают отсутствие Windows/WSL background contention. Source/tool code этого первого probe не был committed/attested: source_verified=false; subsequent class/server-rejection validation исправлена и проверена RED→GREEN, raw не редактируется. Один point/одна replica, VU32 — engineering choice; это не окончательная C_ref, не three-repeat capacity qualification, не доказательство генераторного headroom и не H1/H2/H3 result.

Текущие focused tests:25 PASS (full344 PASS/1Windows skip до final ownership fix), включая bounds до mutations, cohort arithmetic/drain, unknown tail/drops, duplicate/foreign/class mismatches, physical server rejection и retained timeout streams/checksums. Collision cleanup и partial-start raw capture также проверены RED→GREEN: pre-existing project не мутируется, частичный startup не теряет доступные логи. Общий CI/последующие checks — PROJECT_STATUS.

## Дальше

### Завершённая предварительная сетка replica-1

После первого probe выполнены восемь **отдельных** runs с одинаковыми128VU,10s warmup/20s measurement,seed1001 и тем же app image ID. Планы coarse/refine/refine365 сохранены до соответствующих запусков; подбор сетки — exploratory calibration, не main preregistration. Первый32VU point не включён в эту кривую.

| Target rps | Отправлено в measurement | Ошибок | Goodput rps | p99 full-call success, ms |
|---:|---:|---:|---:|---:|
| 200 | 4000 | 0 | 200 | 12 |
| 300 | 6000 | 0 | 300 | 12 |
| 350 | 7000 | 0 | 350 | 13 |
| 365 | 7300 | 0 | 365 | 13 |
| 375 | 7500 | 12 | 374.4 | 183 |
| 390 | 7800 | 350 | 372.5 | 185 |
| 400 | 8002 | 414 | 379.4 | 184 |
| 500 | 10000 | 2274 | 386.3 | 179 |

Все восемь data-quality/physical checks PASS, generator drops0; global actual86392, measurement57602sent/3050errors. Boundary pacing gaps1/run сохранены, а не объявлены drops; измерительные cohort counts не заменены интегралом offered rate. Error/SLO fractions имеют исходные знаменатели, conditional success p99 не усредняется между rates. На375rps6279SLO violations; на390/400/500 — все измерительные sends нарушают SLO, включая ошибки. Более низкий success p99 на500 относительно400 не означает улучшение качества при выросшей error fraction.

В **одном run на rate** соседние365pass/375fail дают relative gap10/365≈2.74%; это не three-repeat qualification и не окончательная C_ref. Direct full-call quantiles не являются matched DAE/no_age native pilot reference для H2. Итоговая C_ref остаётся null; масштабирование этого single-node числа на4реплики не выполняется.

`experiment-data/manifests/t16-direct-probes-20261022.json` связывает raw dirs/reports и figure inputs, SHA `c20874d99fa041b8526bcee86fc06aecddc42c02683b0c3786d05cb271ad7b8e`. Fresh calculation каждого run совпал с retained report; runtime identity/GOMAXPROCS1 и отсутствие owned containers/networks проверены отдельно. Это не runtime interval coverage/isolation proof.

`experiment-data/analysis/direct-replica1-refined-20261022/`: analysis.json, data.csv, recipe.py, curve.png/svg, SHA256SUMS. PNG просмотрен; analysis SHA `a19d7b52c90c68e9ce3b2e647325023b71ba1606df23fdc1018d8a9cd66ef228`, PNG SHA `c9945fb1f66bc012a705a0665b17aa441008b3972043b39acd314574415b06b8`. Рецепт воспроизводится из корня `python <путь-к-recipe.py> <новый-output-dir>`; raw/source paths и hashes сохранены, final raw-file hash guards проверены. Предварительная standalone replica curve не означает завершения canonical V01: остальные replica/generator/router inputs и общая CLI integration ещё нужны. Старый coarse artifact сохранён отдельно, не перезаписан.

Завершённую n1 сетку использовать как предварительный bracket; далее независимые три повтора и pass/fail bracket≤5% на каждой реплике и четырёх равных потоках; generator no-op/headroom, resource/clock monitoring, router overhead, warmup и matched pilot. V01/V08 строятся из actual inputs. C_ref сохранять только после полного методического критерия, не брать200rps из первого удачного probe. Native precision может остаться measurement-limited; это запрещает5% H2 claim, но не делает functional data фиктивными. Main/freeze требуют отдельного согласования.
