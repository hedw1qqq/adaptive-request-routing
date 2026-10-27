# E10: библиотечный harness, functional verification

28.10.2026. [Scoped plan](../architecture/e10-benchmark-plan.md). Добавлены только test/benchmark files публичного пакета routing; production API/policies/HTTP не менялись. Это первый слой E10; V08, fast HTTP, lean accounting и полный collector остаются открытыми.

Base V01 PR41 merged `ab7d82df7765f7d272c63d4b6e699f7acb2f3176` после exact head `39c7969ef0423305c8e745459be6a22caa304e68` CI40586592885 all3SUCCESS и self-review. Merge main CI проверяется отдельно. E10 выделен в собственную ветку; этот слой не присваивает метрикам V01 дополнительных qualifications.

`BenchmarkE10Cycle` охватывает G3/default × N4/32/128 × C1/64:18cells. Каждый op выполняет public Pick → attempted-success Complete; real default clock, zero simulated service, общий pending accounting/Decision copy. Worker count точный, число cycles распределяется целочисленно, barrier и result slots создаются до timer, все workers join. После timer проверяются exact completed count и inflight=0; Close errors делают benchmark failed. При ошибке CPU counter balancer закрывается до release, чтобы workers завершились без длинной работы.

Go ns/op/B/op/allocs/op и existing Pick WaitDuration/op сохраняются. Linux CPU metric — process user+system RUSAGE_SELF interval/op, включая runtime/GC/harness, без заявления exclusive policy CPU или абсолютной точности. На Windows cpu-ns/op отсутствует; проверен именно пропуск поля, а не0. Complete mutex wait не измерен Pick receipt.

## Выполнено

- Linux3focused tests с `-race`: full cycle/exact partition по всем18cells при1и131cycles, join при Pick failure, CPU counter support/monotonicity — PASS.
- Полный `go test -race ./routing -count=1` PASS; `go vet ./routing` PASS.
- Cross-compiled актуальным Go1.27.2 Windows test executable, реально исполнены3focused tests на Windows — PASS.
- **Functional smoke, не performance samples:** Linux/Windows `-benchtime=1x -cpu=4`,18cells на каждой платформе, всего18cycles/platform. Exit0, exact names/N/C/unit grid и metric omission проверены. Значения ns/op/CPU/alloc в этих stdout не интерпретировать: startup/sampling overhead и единственная операция не дают приемлемой performance estimate.
- Go CI job дополнен тем же одноцикловым Linux smoke, с явной меткой not performance evidence; результат exact PR head проверяется отдельно, локальный PASS не приписывается CI.
- Local ignored proof `experiment-data/functional/e10-harness-20261028`:9payloads/13,269bytes, captured working source files, logs/report/manifest/SHA. Manifest SHA256 `5d8442729989fcfb9c954def49da98a15b56384d3c070b5c06de17e228ce1b64`; entries rehashed. Это partial source capture, не full provenance qualification; performance_sample=false, formal E10 samples=0, research_results=false.

Первый запуск Windows binary получил неверно разобранный PowerShell flag `-test.run`: usage/error сохранён в tmp/e10-windows-focused-20261028.log. Повтор с literal quoted `-test.run=E10` прошёл; это ошибка invocation, не выполненный benchmark sample.

## Граница результата

Formal180microbench samples и60fast HTTP runs не запускались. Нельзя использовать эти smoke values для H5 CPU ratio/CI, overhead ranking или выбора параметров. Перед измерениями нужны fresh PC readiness, зарегистрированные timing/order/env/resources, full raw collector/provenance/manifest, harness/control sensitivity и отдельная проверка точности/CPU attribution. `go test` без `-bench` выполняет лишь bounded functional tests. T16/T17 остаются In Progress; C_ref/precision/main/science/backup gates не повышены.
