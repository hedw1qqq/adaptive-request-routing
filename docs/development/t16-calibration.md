# T16 — прямые предварительные измерения

Автор22.10.2026 выбрал текущий Windows/WSL/Docker Desktop и локальный experiment-data вне Git. [Scoped plan](../architecture/calibration-plan.md). `scripts.calibration_direct` измеряет одну replica без router; не запускает main, не выбирает окончательную C_ref и не подтверждает native accuracy.

Актуально24.10: source/runner/batch integration принята в PR35; [six-run monotonic replica1 probe](t16-monotonic-replica-calibration.md) завершён с independent audits и export. Ниже — исторические commands/наблюдения, включая wall-clock grid и clock diagnosis; их не объединять с новым source. Следующая задача — остальные/aggregate replica flows, headroom и warmup; C_ref=null.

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

Завершённую n1 сетку использовать как предварительный bracket; остаются независимые три повтора и pass/fail bracket≤5% на каждой реплике и четырёх равных потоках, generator no-op/headroom, resource/clock monitoring, router overhead, warmup и matched pilot. Сначала устранить найденный ниже clock blocker данного профиля. V01/V08 строятся из actual inputs. C_ref сохранять только после полного методического критерия, не брать200rps из первого удачного probe. Native precision может остаться measurement-limited; это запрещает5% H2 claim, но не делает functional data фиктивными. Main/freeze требуют отдельного согласования.

## Проверка генератора: четыре сохранённые попытки

Новый opt-in профиль `--target-mode fast` использует тот же существующий HTTP/FIFO/256-byte response, но deterministic demand1ns. Это near-no-op: timer/HTTP/logging cost ненулевой. Параметры ниже одинаковы кроме отмеченных изменений:3000rps,10s warmup+20s measurement,512 fixed VU,seed1001,replica quota1CPU/cpuset0/512MiB, generator cpuset8–11/2GiB. Это предварительная проверка диапазона; окончательные λ_max/VU и нормативный1.5×headroom ещё не определены.

```text
python -m scripts.calibration_direct --target-mode fast --rate 3000 --warmup 10 --seconds 20 --vus 512 --seed 1001 --replica-cpus 0 --generator-cpus 8-11 --generator-cpu-quota 4 --observe-generator
```

**Не запускать этот профиль повторно до диагностики clock failure.** Команда документирует использованные входы. Default mode остаётся replica10ms, quota2CPU. `--generator-cpu-quota` принимает целое1–4, не больше размера CPU set. `--observe-generator` сохраняет supplementary bounded Docker stats JSONL с sampling brackets/unavailable attempts; основной collector читает stdout независимо. Thread stop/join и ошибки сохранения проверены. Docker memory — cgroup working set, **не process RSS**; эти samples не подтверждают полное interval coverage/isolation.

| Raw directory suffix (`calibration_direct_…`) | CPU quota | Runtime guard | P | A | C | Drops | P−A−Drops | Итог |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| aeeb3bb07aae | 2 | нет | 90000 | 87682 | 87682 | 2051 | 267 | quality=false |
| 860c341a3db7 | 4 | нет | 90000 | 89987 | 89987 | 0 | 13 | quality=false |
| 185b2853e5bd | 4 | 1s | 90000 | 90000 | 89999 | 0 | 0 | exit110, clock failure |
| 72332a56eedd | 4 | 1s + failure diagnostic | 90000 | 90000 | 89999 | 0 | 0 | exit110, clock failure |

Первые два имеют closed physical streams, но accounting invalid; report status=observed не означает quality PASS. При quota2 максимум sampled CPU207.5%, cgroup memory404.1MiB; при quota4 —284.67%/409.4MiB. В measurement fast replica queue/service p99 соответственно15890/14120ns и16610/14861ns; client full-call p99=174ms и9ms. Это exploratory observations разных engineering configurations, без causal CI/научного сравнения. Кванты Date.now дают в быстром профиле нулевые длительности; они не доказательство нулевой latency или высокой точности.

По pinned k6 source выявлен возможный cutoff: duration context создаётся до preallocated VU activation, emission start — после. [ADR0050](../adr/0050-generator-end-guard.md) добавляет zero-rate1s tail внутри прежнего5s drain, runtime gracefulStop4s; logical arrivals/measurement/общий35s budget не меняются. Неучтённые slots не объявляются dropped и tolerance≤1 не увеличен. В двух новых attempts residual исчез, **но оба невалидны по другому основанию**.

Во втором clock failure work_index22772: before1792692860823ms, after1792692860822ms, scenario_start1792692853228ms. Зафиксирован backward1ms; источник сбоя внутри host/runtime clock chain ещё не установлен. В предыдущем attempt timestamps не были залогированы — размер его clock step неизвестен. Нельзя синтезировать отсутствующий client terminal из replica/native или подменить отрицательную длительность0. Оригинальные stdout/stderr, physical stream, failed report, manifest/SHA сохранены; derived successful client/summary files для этих failed runs не публикуются. P/A/C здесь прочитаны из original ARR_SUMMARY, не из успешного structured collection.

После двух consecutive clock-invalid данного профиля нагрузочные повторы остановлены. Отдельная `clock_only_dc9991d9f5d9`: тот же pinned Docker k6/quota4/cpuset8–11,4VU×1000000 последовательных Date.now без HTTP, observed regressions0. Это короткая диагностика; она не отменяет HTTP failure и не устанавливает bound. Системные time/WSL settings не менялись. Следующий зависимый шаг — воспроизводимая диагностика wall/monotonic/HTTP clock chain на выбранном ПК и затем заранее записанный контрольный probe. Изменение измерителя потребует отдельного явного ADR/contract review; сейчас Date.now/native contracts сохранены. Независимые инженерные задачи могут продолжаться.

Все четыре raw trees проверены по SHA256SUMS (24/24/20/20files), отсутствие owned containers/networks проверено непосредственно daemon. Plans сохранены до runs, dirty source snapshots отдельно; source_verified=false. Каталог `experiment-data/manifests/t16-generator-probes-20261022.json`, SHA `a9c2999d214bffc0e82e601288801600d651f69053339d75cd71b5f268859197`, связывает attempts/reports/checksums/diagnostics. Report SHA последнего failed run `148d1895ddd2584920ebc23a2a1043297e8b2b24a514f1d5cf8d00ceb59428c1`. Финальные C_ref=null, generator_headroom_verified=false, precision_verified=false, research_results=false; independent backup отсутствует по решению автора.

## Проверка изменения генератора

### Воспроизводимый SDK clock tool23.10

`tools/k6-clock-spike/` и `scripts/build_k6_clock_spike.py` воспроизводят техническую проверку на exact pinned k6 source e0887846143ab176d4b5483c9d52cf3b3e009f1a. Go1.27.2, vendor/CGO0/trimpath, отдельный SDK checkout; stock archive/default producer/locks/main runner не заменяются. Build tag изолирует SDK imports от основной Go-библиотеки. [Команды и границы](../../tools/k6-clock-spike/README.md).

Первый SDK spike native/Docker:4VU×1000readings в каждом окружении, общий epoch/scenario origin с monotonic component, setup без scenario корректно rejected, backwards JS Date.now fixture не нарушает monotonic source. Отдельная natural-wall8s диагностика16VU дала9349371pairs,4negative wall observations и0negative monotonic; observed min pair1470ns **не clock resolution/error bound**. Это источник для технического решения, не H1/H2 result. SDK CLI фактически сообщает custom pseudo-version/dirty и extension list; не записывать его как stock2.3.0 release.

Версионируемый builder проверен23.10 на Linux-native SDK checkout; предварительная `/mnt/c` попытка завершилась Git preflight timeout15s до build и сохранена. Timeout теперь bounded60s, clean/pinned-source требования сохранены.8Go unit vectors и16focused Python tests (6tool+10direct), root Go package discovery PASS. Два builder runs native/Docker прошли; executable bytes на этом ПК совпали: SHA `aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14`. Это не cross-host reproducibility proof. Final output `experiment-data/calibration/k6-clock-tool-final-20261023` содержит manifest/SHA/исходники/команды/build info/raw/report; report SHA `5dd3184fc18f3dd9b66c110ab7ade1f47e858ef6a950b693271fc5460b034ed6`.

Каталог `experiment-data/manifests/t16-k6-clock-spikes-20261023.json`, SHA `83000e71a4b1ca52f26d60ee7f38455415d696b1e3523c3efd740788f7d922d8`, связывает5attempts, включая preflight failure. Checksums/file manifests и отсутствие owned containers проверены независимо. Ignored scratch/artifact roots отделены локальными go.mod: snapshots не попадают в основной go test, frozen raw subtrees не меняются. Все data/source/accuracy/science flags прежние, C_ref=null. Это ещё **не интегрированный HTTP producer**: дальше opt-in direct calibration и новый явный source/anchor contract, затем общий runner/binding; native H2 gate отдельно.

Final lifecycle check23.10: builder теперь kills/joins свою process group при timeout/interrupt, прежде чем публиковать partial artifacts; исходник builder тоже сохраняется в raw. Linux7focused SDK Python tests PASS, Go8vectors и native/Docker4VU fixtures нового writer PASS. Новый immutable `k6-clock-tool-release-20261023` (это имя локального output, **не stock release**), binary SHA тот же aa0f0e97…; report SHA `fa7bfd1a2450e9c03446df25bc351ab335c465775e839743b2a53c5da658d5b0`. Source-copy/manifest/checksums и cleanup independently rechecked. Каталог `manifests/t16-clock-tool-verified-20261023.json`, SHA `ea7fa087e89a73615b5f896e06392227eab28ca8f75afc947bd497042662f62b`, дополняет предыдущий каталог без изменения прежних raw.

### Диагностика wall/monotonic chain

`experiment-data/calibration/clock_chain_20261022`: отдельная8s Go-проба,16workers с runtime.Gosched между двумя time.Now, тот же Docker runtime image/cpuset8–11/quota4/2GiB/GOMAXPROCS4,network none. Source/compiled binary/command/plan/stdout/inspect/report/SHA сохранены.48345422pairs;16negative UnixNano intervals,0negative Time.Sub intervals. Min wall delta−1931697ns, min monotonic delta510ns. Wall−monotonic change в examples [−1933482,−1933462]ns. Examples всех workers clustered в одном мгновении: согласуются с **одним общим** wall correction около−1.933ms, не16independent failures. Toolchain Go1.27.2 отличается от k6 Go1.26.8; probe не full-chain absolute accuracy reference. Native timing не «откалиброван» этим сравнением.

Fresh read-only Ubuntu observation `clock_services_20261022`: systemd-timesyncd active/running/enabled, NTP=yes/NTPSynchronized=yes; journal не предоставил entries. Это не доказательство виновности службы. OS/WSL/time configuration не изменена. Время corrections в этих observations не обосновывает периодическую модель без отдельного повторения. Pinned k6 execution API тоже использует UnixNano, поэтому простая замена Date.now на currentTestRunDuration не гарантирует monotonic interval; [source evidence](../../load/precision-report.md).

Каталог `experiment-data/manifests/t16-clock-chain-diagnostic-20261022.json`, SHA `36a319b7fee79a9d393f2377a716341b3b0a385f88f30e3c22d548602d1caf35`, связывает raw/исходник Go, binary, read-only service observation и exact pinned k6 source. Independent checksum verification PASS, owned probe container удалён с проверкой ID/name/daemon. Всё local-only; research_results/accuracy_verified=false. Диагностика сузила проблему до discontinuity wall clock относительно monotonic в Docker, но источник системной коррекции ещё не установлен.

После **явного разрешения автора** выполнен один controlled trial `clock_chain_no_timesyncd_20261022`: исходное Ubuntu-22.04 systemd-timesyncd active/running/enabled, временная остановка41.86s, тот же compiled8s clock probe/cpuset/quota/memory, затем восстановление active/running/enabled с independent readback. Autostart/unit files/NTP config/Windows services/ручные clock settings не менялись. Start phase заранее выбрана околоUTC second17 на основании exploratory наблюдений околоsecond20, не confirmatory registration.

47577507pairs:15negative wall intervals clustered при одной общей коррекции,0negative monotonic; most negative wall delta−2457747ns, wall−monotonic change [−2459316,−2459296]ns. Скачок сохранился при остановленной службе; **одной её остановки недостаточно**, actor всё ещё unknown. Нельзя называть15observations независимыми clock steps или отсутствие других коррекций доказанным. New raw/runner/source/binary/plan/control observations/inspect/report/SHA сохранены; SHA и отсутствие owned container проверены отдельно. Каталог `manifests/t16-timesync-trial-20261022.json`, SHA `3e52e67a6edf169756205b85732ee0a5767b10fed15ad4c104c6a2d1a7b60d88`; report SHA `3014e15c7da6487bac7941220ce591dcc5db69d1452142a31c9150d9930f781d`. Trial завершён, системная служба **не оставлена выключенной**. Повторных service interventions/main runs нет; precision/headroom/science flags прежние.

Ограничение исторической normal replica1 grid: её storage/accounting/physical PASS не было precision/clock-continuity PASS. Более длинный HTTP call может пересечь backward step и остаться положительным; отсутствие negative client duration не доказывает отсутствия clock corrections. Continuous clock monitor этих runs отсутствует. Retained reports/observed bracket/графики не редактируются и не становятся qualified C_ref; clock eligibility остаётся unknown, а не retroactive success. Новый отдельный trial не доказывает конкретный step в каждом старом run и не позволяет «скорректировать» его latency post hoc.

Functional outputs нового mapping также скопированы из tmp в experiment-data/functional (101files/726855bytes), catalog `manifests/t16-functional-checks-20261022.json`, SHA `68a4ec7537719c0a8725c5e82d9c0ec468caa7f51b6e5d71f64f5b25812b9a0e`. Originals не изменены; это копия на том же ПК, не независимый backup.

Node/pinned k6 selftests198 PASS;9real native HTTP fixtures,227client events, plans/summaries проверены offline schema validator в pinned Python. Linux Go `ProducerClock|DecodeProducerAnchor|ProducerPhase` race PASS; Python cross-checks6clock contracts/89actual clients/5control rows PASS. Real Compose round_robin functional probe/independent cleanup прошли с новым mapping (`tmp/arr-functional-01b49298f3f0`); это функциональная проверка, не performance qualification. Full Python349tests OK/1Windows skip (189.050s),10focused после final observer join fix PASS. При остановке observer main ждёт завершения bounded CLI и worker до manifest; нельзя публиковать hashes одновременно с ещё пишущим worker. Итоговый CI — PROJECT_STATUS по новому SHA.

### Direct HTTP opt-in: фактическая проверка23.10

[ADR0051](../adr/0051-monotonic-direct-calibration.md) реализован: `--monotonic-k6-binary` подключает проверенный custom Linux executable read-only; `load/monotonic-workload.mjs` использует общий HTTP/accounting executor. `scripts.monotonic_direct` проверяет completed SDK descriptor/base/ELF/SHA, строгие новые anchor/summary/source DTO и повторную идентичность executable/descriptor после run и перед manifest. Default stock producer/Go host binding не заменён. Custom CLI сообщает фактическую pseudo-version/extension list; фиктивного stock k6_version нет.

| Raw run | Профиль | Global P/A/C/D | Measurement sent/success/errors | Full-call p50/p95/p99, ns |
|---|---|---|---|---|
| `calibration_direct_59b548266330` | fast100rps,10s,warmup0,32VU,quota4 | 1000/1000/1000/0 | 999/999/0 | 358317/602545/890724 |
| `calibration_direct_d825b7f0e834` | fast3000rps,10+20s,512VU,seed1001,quota4 | 90000/90000/90000/0 | 60000/60000/0 | 387969/8878809/18834124 |

Оба используют replica-1/c4/Q64/demand1ns/256bytes, replicaCPU0/quota1/512MiB; generatorCPU8–11/2GiB. Endpoint тот же near-no-op; это probe генератора, не service C_ref. В smoke последний actual send попал в drain, поэтому global1000 и measurement999 согласованы с [start,end), без подмены terminal/cohort. Fast nativeHTTP p50/p95/p99=330506/8780187/18732738ns, observed60000/missing0; native interval wall-based и absolute bound неизвестен.

Report SHA соответственно `86b5cce1f585282db286b16263fd656beaf1a6f40b0a70e610e382f20062a562` и `46bf0a137bd50b75b3647b2bbdf2f48ccfd9f966b2a0f876b7b2aa88e920a6a1`. Binary SHA `aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14`, descriptor SHA `fa7bfd1a2450e9c03446df25bc351ab335c465775e839743b2a53c5da658d5b0`. Заранее сохранённые планы/source snapshots: `calibration/monotonic-http-smoke-plan-20261023`, `calibration/monotonic-fast3000-plan-20261023`. Каталог `experiment-data/manifests/t16-monotonic-http-20261023.json`, SHA `fa360fe35e4e7003ab3c33a8335661ba0ab155dd97be52541822e5bc995d318b` связывает исходные файлы, планы и audits, включая неуспешные harness expectations.

Независимый audit обоих runs: все file checksums, raw-console→derived client/anchor/summary equality, unique IDs, actualphysical client closure/classes/outcomes, nearest-rank quantiles и alias/end−send, measurement windows, отсутствие owned containers/networks PASS. `analysis/direct-monotonic-audit-20261023/audit.json`, SHA `0a5076b40177a76e45efca6bfd8c80deee8218d4e50930bb43e0da1f98d36e14`. Повторяемая functional проверка: `python -m tests.monotonic_direct_check --input <raw-dir>`; actual1000raw повторно PASS. Startup negatives проверены actual SDK без HTTP: missing opt-in, defined empty endpoint, defined empty token отклоняются до arrivals. Shared stock import отклоняет empty token раньше mono guard; первоначальное ожидание текста ошибки harness было неверным и сохранено, audit проверяет actual raw.

Регрессии: Node и pinned stock k6 по228selftests,9actual HTTP fixtures/227events/offline schemas, Go producer clock/phase race и Python6clock/89client+5timeline cross-checks PASS. Полные Go tests/vet/build и Linux full+external-consumer race PASS;359Python tests OK/2Windows skips. SDK-only commit00e4093 CI39956221779 all3SUCCESS; HTTP CI подтверждается отдельно по следующему commit.

**Граница:** quality_verified=true означает закрытые записи/pacing/physical consistency, не final calibration. Full-call source теперь монотонный в opt-in path; абсолютная accuracy/resolution неизвестна, ±1ms sensitivity сохраняется, native H2 gate прежний. Нельзя причинно сравнивать18.834124ms с прежним wall-based9ms как улучшение/ухудшение: profile/compiler/source/time differ. Старые invalid attempts сохранены; новых повторов до PASS на старом source нет. Final generator1.5λmax headroom/VU, C_ref, normative repeats/warmup, resource isolation/source attestation и matched pilot ещё нужны; science flags=false/null. General monotonic host binding/runner/provenance — следующая зависимая интеграция, main не запускалась. Все данные локальные, independent backup невыполнен по решению автора.
