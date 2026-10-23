# T16 — actual SDK native producer и controller

23.10.2026, [ADR0053](../adr/0053-native-monotonic-producer.md). Реализован native API/stream/phase путь; общий RunNative/Compose/CLI/batch/relay/provenance pipeline ещё требует интеграции. Public routing и формулы protocol2 прежние.

## Реализованные контракты

- `LoadMonotonicExecutableReference(binary)` проверяет bounded regular ELF и completed SDK descriptor/fixtures, pinned SDK base/Go1.27.2, actual CLI version, SHA/size; `Check()` повторяет проверку. Streaming binary hash не загружает executable целиком. Reference/descriptor — identity/integrity, source_verified=false.
- `ProducerOptions.MonotonicReference` включает отдельный native Linux/amd64 source. Reference копируется до async ownership, Binary/actual CLI version обязаны совпадать. Общие neutral config, environment whitelist, owned loopback listener, bounded stdout/stderr и Wait/Close/cancel lifecycle сохраняются. Final reference check выполняется после child/handlers join. Default stock preflight2.3.0 остаётся прежним.
- `load/monotonic-bound-workload.mjs` требует exclusive bound flag и owned endpoint; три setup probes/ns/exact ACK, единый process epoch. `ARR_MONO_BOUND_ANCHOR`/`ARR_MONO_SUMMARY` имеют отдельные strict kinds; direct entrypoint не менялся. Legacy clock validation вызывается в legacy setup до data arrivals, не при импорте общего executor.
- Incremental reader имеет отдельный mode/typed channel/record kinds, проверяет source identity/epoch/count closure и source=console. Mixed/legacy/direct messages не принимаются в bound path. `AwaitMonotonicAnchor` не отдаёт queued source failed child; owner всё равно должен мониторить Wait во время phases.
- `RunMonotonicProducerEvents`/`RecordMonotonicBinding` используют общий controller dispatch. Callback получает independent copy до measurement barrier; failure оставляет события unattempted. Условный mono interval не устанавливает absolute accuracy.

## Actual SDK fixture

Go `TestMonotonicNativeProducerLive` запускает настоящий pinned SDK executable через NativeProducer, без shell; HTTP/admin endpoints synthetic. Это проверка contract/lifecycle, **не измерение производительности реальных реплик**. Source/time/HTTP настоящие; научных выводов нет.

Три режима прошли Linux `-race`: normal, cancellation после source и wrong legacy script. В normal **planned90 / actual=terminal=iterations89 / drops0**,89unique client records и89HTTP observations с точными run/request/index/class joins. Разница1 допустима по прежнему boundary tolerance≤1; потерянную отправку не синтезировали. Controller записал один applied state event относительно bound measurement origin с warmup500ms; это synthetic admin ACK, не реальная деградация реплики. Binding/error bound/uncertainty остаются null/false согласно ADR0052.

Python независимо проверил raw→parsed source/summary/client equality, schema, original HTTP observations, seeds/classes, source/host ledger joins, ns interval/UTC projection и timeline origin. Cancel/wrong-script raw сохранены; API их отвергает, child/listener joined. Wrong script не отправил data requests. Fixture environment намеренно содержал чужие direct-mode/token values: native owner их не наследовал.

Из WSL/Linux (пути output выбирать новые):

```bash
ARR_MONOTONIC_K6_BINARY="$PWD/experiment-data/calibration/k6-clock-tool-release-20261023/k6-clock-spike" ARR_MONOTONIC_NATIVE_FIXTURE_DIR="$PWD/tmp/native-mono-new-fixture" /home/igor/.local/share/arr-toolchain/go/bin/go test -race ./internal/experiment -run '^TestMonotonicNativeProducerLive$' -count=1 -v
```

Windows offline audit WSL paths использует **явное** отображение SDK directory, без переписывания raw reference paths:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.monotonic_native_check --input tmp/native-mono-new-fixture --reference-root experiment-data/calibration/k6-clock-tool-release-20261023
```

На Linux с доступными recorded paths флаг `--reference-root` не нужен. Mapping сравнивает hashes/size/descriptor/version; не доказывает native runtime source attestation. CI строит SDK тем же versioned builder, затем запускает actual native fixture и Python check.

## Проверки и сохранение

Node и pinned stock k6:260checks PASS. Focused Go stream/source/phase/reference tests начаты с RED, затем GREEN. Полные Go tests/vet/build, Linux full+external-consumer race и363Python tests OK/2Windows skips. Actual default stock clock/phase regression PASS; Python проверил source/binding/89clients/5control rows. Девять stock HTTP cases:227client records, plans/summaries offline schema-valid, включая expected drops/error/reset/mismatch cases. Это targeted regression после переноса setup validation, не повторная научная серия.

Первый stock phase export не содержал timeline: driver не задал ARR_CONTROL_FIXTURE_DIR. Go fixture прошла, но Python audit закономерно не мог выполниться; исправлен только driver, fresh v2 output с обоими export variables прошёл audit. Первые raw сохранены. Native v1 имел counts; v2 добавляет исходные HTTP observations/explicit API result для независимой проверки, оба attempts сохранены.

Локальные immutable roots: `experiment-data/functional/monotonic-native-producer-20261023` (26files, manifest SHA `75b1a8bbb4ea4c6463785672ae0ca091bf7fd3acf4425469a70bc91c6463724c`), `monotonic-native-producer-v2-20261023` (29files, manifest SHA `d5c8def2892014d31ac29155d1a0dc46da4aaca834a7826877bb7262d0555863`), `monotonic-native-checks-20261023` (source snapshots/logs/stock fixtures). Каталог `experiment-data/manifests/t16-native-monotonic-20261023.json`,162files/SHA `d502bb1bb1b512a8675fbc5a3ee6220eea06b204011b9bc87fffecae5c64e5aa`. Source snapshot — base15da015+dirty, не committed-source seal. Всё local-only, independent backup=false.

CI15da015/39971727297 all3SUCCESS подтверждён отдельно от нового milestone. Новый CI проверять по следующему commit. Далее private relay/forwarder и общий native/Compose/CLI/collect/source/runtime/canonical integration; старые readers отвергают новые markers. До normative calibration/headroom/precision/matched pilot не закрывать T16, C_ref=null, H1/H2/H3 results отсутствуют, main не запускать.

При final review воспроизведено принятие invalid UTF8 descriptor через Go JSON replacement characters; добавлен explicit UTF8 guard. RED и final focused executable/stream/await/phase tests GREEN сохранены отдельно в `experiment-data/functional/monotonic-native-descriptor-fix-20261023` (report SHA `8e905d90b1e423ec951a5cf19ebc55ba9604941577a6fa10c18a1e6a5561acc2`). Это последняя bounded validation correction после full suite; valid SDK fixture semantics не менялись, raw предыдущих source snapshots не переписывался. Новый committed CI дополнительно проверяет весь milestone.
