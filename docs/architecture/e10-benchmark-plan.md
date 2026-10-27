# E10: библиотечный benchmark полного цикла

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
