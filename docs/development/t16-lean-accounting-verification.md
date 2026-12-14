# T16 / E10: lean accounting control

Продолжение30.10: [accounting collection/analysis](t16-accounting-collection-verification.md) реализованы по ADR0066 и проверены на12one-cycle functional cells. Следующий слой — fast HTTP/qualification. Ниже сохранён исходный scoped checkpoint harness.

30.10.2026. [ADR0065](../adr/0065-lean-accounting-control.md) задаёт точную границу сравнения. Реализован test-only harness, измерительных samples ещё нет.

## Изменение

`routing/e10_lean_internal_test.go` содержит статический P2C-LIF control без pending node allocation/link/unlink, node ownership check и oldest-age diagnostics. Он повторно использует production constructor/state/selector/PCG/clock/locking/admission/Lease/Decision/outcome/drain. Owner и exactly-once проверки сохранены. Constructor bridge существует только в test build; обычный публичный API не расширен. Production `.go` files не изменены.

`BenchmarkE10Accounting/{full,lean}/N{4,32,128}/C{1,64}` использует общий с G3 driver: exact partition, barrier, join, Pick + attempted-success Complete, CPU/user+system на Linux, allocations и Pick wait. Interface dispatch теперь общий для обоих controls и G3 и входит в overhead; новые measurements нельзя объединять со старыми source/harness версиями. Старые raw не изменяются.

Разница full/lean охватывает весь исключённый tracking path и его allocation/GC effects, не изолированную цену pointer operations. Это не H5, не HTTP observer-effect и не production-ready альтернативная библиотека. Static health workload ограничивает применимость. При изменении production Pick/Complete нужно пересмотреть test clone.

## Выполненные проверки

- RED на закреплённом Go1.27.2: отсутствуют test bridge/driver/helper, ожидаемый build failure. Первая попытка системным Windows Go1.23.6 остановилась на version requirement до компиляции; её не считать RED поведения. Исправлять go.mod под старый компилятор не стали.
- WSL Go1.27.2: focused `TestE10` и focused race PASS. Overlapping131leases ×3rounds ×N4/32/128 дают одинаковую selection sequence/inflight у full/lean; arbitrary-order Complete освобождает всё. Проверены invalid/nil/foreign/duplicate tokens, failure workers, Close с outstanding obligation, clock-error release, overload/no-healthy/sequence guards и отсутствие list nodes у lean.
- Full `go test -p 2 -timeout 180s ./...` и `go test -race -p 2 -timeout 180s ./...` PASS; `go vet ./...`, `go build ./...` PASS. Внешний consumer `go test -race -timeout 60s ./...` PASS. GOMAXPROCS=4, GOTOOLCHAIN=local/GOPROXY=off/GOSUMDB=off.
- Windows/amd64 test binary собран закреплённым Go1.27.2 cross-compile и выполнен нативно с `-test.run=^TestE10 -test.count=1`: PASS. Это не Windows race suite.
- 35 focused Python tests `tests.test_e10_benchmarks tests.test_analysis_overheads` PASS, включая запрет чтения accounting rows как G3 samples. Full Python suite в этом изменении не повторялась; production Python не менялся.
- Обычный `go doc ./routing` успешен: Balancer присутствует, test bridge отсутствует; production GoFiles не содержат `_test.go`. Отдельный запрос неизвестного символа вызвал offline module-lookup diagnostics и не использован как самостоятельное доказательство. gofmt и git diff --check PASS.

Benchmark не запускался: ни новые timing samples, ни pilot/HTTP load не создавались. Unit/regression timings не являются экспериментальными результатами. Это проверка функционального harness, не точности OS CPU counter.

Source commit: `298a3a9a5537c40b8f86de227ac0167ec4055900`. Локальные точные source copies/logs/verification.json сохранены в `experiment-data/functional/e10-lean-verification-20261030`; catalog `experiment-data/manifests/t16-lean-engineering-20261030.json`:28files/343540bytes, SHA256 `7d623090463298b929642b0313e651e4c9aab9eb7737c48cadcf03771d6bcb59`. Все28entries повторно rehashed; sidecar SHA256 сохранён. Это local engineering evidence, не main execution receipt; independent backup=false. Системный Go version error и неоднозначный unknown-symbol doc diagnostic сохранены вместе с успешными проверками.

## Остаток

Существующие collector/parser/V08 поддерживают только BenchmarkE10Cycle. Lean coverage остаётся unavailable до отдельного bounded collection/reader/normal analysis и реальных разрешённых samples. Следующая конкретная инженерная задача — добавить family accounting в отдельный план/парсер с явными full/lean IDs, block/order/source controls; не ослаблять G3 parser и не повышать существующие smoke flags. Затем fast HTTP on/off и complete eligibility/reproduction.

T16/T17, AC09–AC12 остаются открытыми. C_ref=null, H2 absolute precision UNKNOWN, independent backup=false. Formal/pilot E10 performance samples0. Hosted CI blocked по billing/spending annotations родителей PR45/46; локальные PASS не заменяют hosted CI и не разрешают merge.
