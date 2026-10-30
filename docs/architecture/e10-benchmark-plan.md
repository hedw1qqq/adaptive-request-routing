# E10: библиотечный benchmark полного цикла

30.10 продолжение — [ADR0066](../adr/0066-accounting-collection-and-v08.md)/[accounting verification](../development/t16-accounting-collection-verification.md): bounded collection/reader/V08 уже принимают отдельную full/lean family. Actual12one-cycle functional cells/CLI/normal figures проверены, performance samples0. Следующий незавершённый слой — fast HTTP и qualification/eligibility, не повторная реализация accounting pipeline. Ниже предыдущие scoped plans.

30.10: [test-only lean control](../adr/0065-lean-accounting-control.md) и [проверки](../development/t16-lean-accounting-verification.md). Harness full/lean реализован без production/API изменений. Его collector/reader и measured samples ещё отсутствуют; V08 lean остаётся unavailable. Общий interface driver входит в overhead новой source версии; не объединять старые и новые harness measurements.

Продолжение28.10: [ADR0064](../adr/0064-overhead-analysis-adapter.md)/[V08 microbenchmark verification](../development/t17-overhead-verification.md). Microbenchmark reader/renderer уже реализованы; fast HTTP/lean/H5 и другие gates открыты. Ниже сохранён первоначальный порядок реализации.

28.10.2026. Scoped plan по senior-architect. Независимая инженерная часть T16/V08 после ADR0063; новые performance measurements требуют отдельной готовности ПК. Ни H5, ни T16/T17 этой задачей не закрываются.

## Граница изменения

Добавить opt-in Go benchmark в routing external consumer test package: G3={p2c_lif, p2c_peak_ewma, p2c_dae}/default, N={4,32,128}, ровно c={1,64} worker goroutines. Использовать public New/Pick/Lease.Decision/Complete/Close, default production clock и параметры, fixed routing seed. Никаких изменений production policy/API/HTTP/raw schemas. Существующий queue benchmark сохранить отдельным.

Один op = один Pick и один Complete с Attempted=true/Success. Это zero-service microbenchmark overhead: реальные elapsed times lease входят в feedback, искусственная network/service latency не подмешивается. Его нельзя интерпретировать как workload latency или throughput сервиса. c означает количество workers, а не гарантированно64одновременных leases; реальное overlap зависит от scheduler/GOMAXPROCS. GOMAXPROCS фиксирует будущий launcher и сохраняет в metadata, не функция benchmark.

## Счётчики и жизненный цикл

До timed region создать balancer/replicas, workers, barrier и result slots. Распределить b.N целочисленно между ровно c workers; стартовать после общего barrier. Ошибки возвращать в slots, не вызывать b.Fatal из goroutines. Всегда join всех workers. После StopTimer проверить completed total=b.N и inflight=0; затем Close вне измерений. Нет retries.

Стандартные Go ns/op, B/op, allocs/op сохраняются. CPU counter на Linux — process user+system через syscall.Getrusage(RUSAGE_SELF), interval вокруг timed region, cpu-ns/op. Это CPU всего benchmark process, включая runtime/GC и небольшой harness overhead, не эксклюзивный CPU внутри policy. На других OS CPU metric отсутствует, не подставляется0. Ошибка поддерживаемого counter делает sample failed.

pick-wait-ns/op = сумма уже существующего immutable Decision.WaitDuration/b.N. Это диагностический Pick mutex span; Complete mutex wait не измерен этим полем. Decision copy и суммирование входят в measured common overhead; clock spans не объявляются абсолютно точными. CPU samples не складываются с elapsed, HTTP data и independent quantiles не вычитаются.

## Проверка и следующий этап

1. Unit checks выполняют bounded число cycles для всех18cells, проверяют exact partition, attempted feedback, counters, no leak, failed Pick и unsupported/working CPU counter. Это functional checks, не E10 samples.
2. Focused race, Go compile/vet и regression public contract; benchmark при обычном go test не запускается.
3. Отдельный будущий collector сохраняет source/toolchain/environment/raw stdout/stderr/exit status/units/order/seed/CPU affinity/GOMAXPROCS, manifest/SHA. Formal180samples=18cells×10repeats планируются отдельно; -benchtime/-count/order фиксируются до запуска. Не считать test timings результатами.
4. V08 reader/figures, fast HTTP observations on/off, lean accounting reference, independent repetitions/CPU attribution/H5 interpretation — отдельные незавершённые части E10. Этот harness не создаёт fictitious raw artifacts и не присваивает scientific eligibility.

Риски: оптимизация compiler, startup barrier/CPU sampling overhead, shared-process GC и фактическое overlap. Public results используются и проверяются, setup вне timer, пояснения сохраняются; чистый no-op/harness control и profiling нужны перед интерпретацией малых различий. Текущая задача проверяет исполнение и учёт, а не достаточность measurement precision.

## Collector: конкретный контракт следующего слоя

Scoped design28.10, продолжение этого плана по senior-architect. Затронуты новый `scripts/e10_benchmarks.py`, focused Python tests и существующий bounded subprocess helper в `scripts/build_provenance.py`; production Go/HTTP/API/math не меняются. Аналитические sources не редактировать во время уже запущенного V01 replay: publisher проверяет их неизменность перед публикацией.

Collector сохраняет отдельный immutable directory: `plan.json`, `environment.json`, `report.json`, по два точных byte-stream файла stdout/stderr на каждую начатую sample, `manifest.json` и `SHA256SUMS`. Лимиты:512files/32MiB всего, stdout64KiB/stderr64KiB на command; source metadata≤8MiB. Manifest не является main execution receipt. Использовать имеющиеся source_file/stream_hash/path guards, fsync и atomic no-replace publication; не создавать фиктивный `execution-receipt.json`, чтобы обойти требования другого формата. Output не пересекается с source/raw и никогда не перезаписывается. Ошибочные/прерванные попытки сохраняются с причиной; они не дают пригодных samples, повтор автоматически не запускается.

План содержит G3×N{4,32,128}×C{1,64}×repeats, permutation order seed и fixed RoutingSeed1001 существующего harness. Каждая sample — отдельный Go process, count1, ровно один anchored benchmark path; не использовать `-count=10` как независимые процессы. GOMAXPROCS задан явно и сверяется по stdout suffix (при1 Go suffix не добавляет). Linux affinity устанавливается и читается у collector до/после; Go child наследует её. Это не sampled runtime enforcement readback каждого child: полный resource gate отдельно. Исходная affinity collector восстанавливается в finally с проверкой. Go env/version, разрешённые runtime env fields, host/platform/CPU, executable path/hash, Git commit и hashes всех tracked Go sources/go.mod плюс collector/helper сохраняются до/после. Это observed source/runtime evidence, не доказательство полной scientific source qualification. Секреты и полный environment не записывать.

Режим functional smoke:1repeat/benchtime1x, explicit performance_sample=false. Отдельный pilot mode:1–3repeats,18–54samples, duration1–60s, свой immutable план; эти данные не входят в будущую formal-серию. Formal measurement mode:10repeats/180samples. Duration и порядок фиксируются до запуска; fresh PC readiness обязательна для обоих измерительных modes. Наличие флага запуска не доказывает согласие автора; агент сверяет текущую readiness отдельно. Formal180samples и H5 не считаются выполненными по smoke или pilot. Fast HTTP60runs и lean baseline остаются отдельными частями E10, а не подменяются этим collector.

Парсер независимо проверяет exact benchmark policy/N/C/CPU suffix, один result row, positive integer iterations, PASS/exit0 и Go platform/package headers. Метрики: ns/op, B/op, allocs/op, pick-wait-ns/op; cpu-ns/op обязателен только на Linux и отсутствует на неподдерживаемой платформе, missing не превращается в0. Все значения finite/nonnegative, дубликаты/unknown units/extra benchmark rows/неверная identity отвергаются. CPU — process user+system, Pick wait не включает Complete wait. Порядок unit pairs не важен. Строки compile/test failure, timeout, truncated output и malformed stdout сохраняются как failed attempts. Existing bounded helper должен отдавать фактически наблюдённый returncode в исключении, сохраняя ProvenanceError compatibility; неизвестный код явно null.

Проверки до реальных измерений: RED→GREEN parser/plan boundaries, Linux/unsupported CPU omission, exact18cells/180order, negative infinity/NaN/duplicate/missing/identity/exit/header, byte limits/no-overwrite/source mutation/failed retention. Для subprocess изменения — прежний focused provenance suite и failure/timeout/output-bound regressions. Live one-cycle fixture допускается только как functional check, без performance claims. Collector code и CLI help не запускают benchmark при import. Затем подключить отдельный reader/V08 к общему analysis publisher; до этого V08 остаётся pending. Это последовательность реализации, не объявление уже существующих возможностей.

### Файловая граница WSL / Windows

Actual functional collector на source60a63d1 выполнил18cells/1x, но Linux atomic no-replace rename на/mnt/c вернул errno22. Sealed45file stage проверен и опубликован существующим Windows `publish_directory` без reseal или повторного Go исполнения; original CLI exit1 сохранён. Это не разрешает unsafe replace fallback.

Перед Go jobs native mode проверяет atomic publication на пустой owned probe directory; неподдерживаемый FS отклоняется до нагрузки. Для данного Windows/WSL хоста добавить explicit `--publication-python` (нативный Windows Python executable). Этот режим проверяет Windows helper до Go; пути переводятся штатным wslpath. Helper принимает только stage/target внутри своего experiment-data/overhead, повторно verifies sealed raw и вызывает Windows no-replace publisher. Его `--publication-probe` и `--publish-stage` не исполняют Go, не меняют payload и не создают scientific receipt. Сохранять mode/path/hash/probe stdout; final publication stdout/stderr находятся отдельными sibling logs, чтобы не дописывать sealed root. Проверка после переноса обязательна; наличие completed report в неопубликованном stage не считать успешным CLI. Source/runtime enforcement/precision qualifications остаются false.
