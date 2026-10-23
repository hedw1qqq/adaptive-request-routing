# T16 — monotonic host clock ledger

23.10.2026, [ADR0052](../adr/0052-monotonic-producer-binding.md). Реализован первый host-contract шаг; основной producer/relay/runner **ещё не интегрирован** с новым источником.

## Поведение

`NewMonotonicProducerClock` повторно использует owned ProducerClock, выбирая отдельный ns mode/path. Три setup probes с одним epoch имеют строгие schemas/order/identity, bounded body и ledger; ACK echo после записи host receive/send. Mutex не охватывает HTTP IO. `BindMonotonic` проверяет source против ledger, вычисляет conditional interval/midpoint и возвращает monotonic measurement anchor; повторный Bind/replay запрещён. Legacy constructor/path/Bind остаются отдельными.

Новые source/binding DTO имеют собственные kinds; direct ADR0051 anchor не расширен. Внутренний schema registry явно разрешает четыре новых clock schemas. Python `validate_document` независимо пересчитывает joins/interval/width/UTC projections; actual wall receipt остаётся diagnostic и может расходиться с monotonic elapsed. Ни timestamp clamp, ни fallback к launch/stdout нет.

Deterministic vector: S5000ns, O5100ns; source s_i=1000+1000i, r_i=s_i+200; host h2_i=100+1000i, h3_i=h2_i+20. Receipt10000ns даёт L3920/U4100/width180/midpoint4010ns. Это **заданные test values**, не измеренная точность часов. ClockErrorBound/Anchor.Uncertainty=null, H1/H2=false независимо от narrow interval.

## Проверки

Сначала сохранён ожидаемо некомпилируемый тест до реализации. Затем focused Mono/legacy tests PASS: exact ns arithmetic/monotonic anchor, distinct mode/path, malformed/null/duplicate/unsafe/foreign/extra fields, order/epoch/backwards host, contradictory/missing probes, marker/receipt/warmup, bind-once и concurrent replay. Actual localhost3HTTP exchanges проверены на Windows и Linux; Go source/binding independently пересчитаны Python. Эти fixtures моделируют producer в Go, **не заменяют actual SDK→relay→runner integration**.

Команды из корня:

```powershell
$env:ARR_MONOTONIC_CLOCK_FIXTURE_DIR = Join-Path (Get-Location) 'tmp/monotonic-host-new-fixture'
go test ./internal/experiment -run '^TestMonotonicClock' -count=1
Remove-Item Env:ARR_MONOTONIC_CLOCK_FIXTURE_DIR
.\.venv\Scripts\python.exe -X utf8 -m tests.monotonic_clock_check --input tmp/monotonic-host-new-fixture
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_monotonic_clock tests.test_contracts tests.test_monotonic_direct tests.test_runtime_resources -q
```

Выбирать новый fixture path. На Linux те же Go tests выполняются с `-race`; pinned Go1.27.2. 28focused Python tests PASS. Go full tests/vet/build и Linux full+external-consumer race PASS. Полный Python suite:362tests OK/2Windows skips; log сохранён отдельно после завершения. CI добавляет отдельный host-clock fixture/cross-language step; он не является accuracy gate.

## Сохранённая evidence и пределы

`experiment-data/functional/monotonic-host-binding-20261023`: Windows/Linux JSON fixtures, исходники и schemas, RED/GREEN и полные Go/race logs, report/manifest/SHA256SUMS. 24files до manifest/checksums; report SHA `0d4342b2751fc5ddfc323d7c482f8ca5f4341ed485aa273c315daabe733d9fbb`, manifest SHA `459f9aa3f580a6f3ba8cac5996e08e091bd93d63fd06e38ebaaadf6af4ff6a47`. Base commit2cf250c+explicit dirty source snapshots, source_verified=false; это functional traceability, не committed source attestation. Локальная копия не independent backup.

CI2cf250c/39963110936: Go и schemas jobs SUCCESS. Все functional steps, включая SDK module и direct1000request HTTP audit, SUCCESS; **весь container job cancelled по20minute limit**, annotation прямо указывает timeout. Нельзя называть весь CI зелёным. Общий container timeout увеличен до30min; шаги/их внутренние ограничения/проверки не удалены. Новый CI проверять по следующему commit.

Следующий implementation gap: bound JS entrypoint с3ns probes и новым source kind; incremental Go producer stream/phase callback; explicit native/Compose clock mode с SDK executable provenance; authenticated private relay/forwarder; offline run/runtime/canonical source readers. До actual owned run и этих joins main backend остаётся legacy. Затем normative C_ref/headroom/warmup/repeats/matched pilot. Absolute relative-rate/drift bound и native H2 accuracy по-прежнему открыты; conditional width не их замена. Main не запускалась, научных результатов нет.

Final checks catalog `experiment-data/manifests/t16-monotonic-host-20261023.json`, SHA `021a25206fc4313235492233bcaa6586a9819834ecd735023380ab77628a5cd0`, связывает исходные host fixtures и отдельный completed full-Python/CI logs output. SHA inventories перепроверены; прежние raw не редактировались.
