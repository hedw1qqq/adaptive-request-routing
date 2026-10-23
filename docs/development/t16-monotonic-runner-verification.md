# T16 — SDK через общий native/Compose coordinator

23.10.2026, [ADR0055](../adr/0055-monotonic-runner-integration.md). Общий RunNative/RunCompose и CLI теперь принимают явный SDK reference. Default stock source сохранён. Это проверка работоспособности стенда, не калибровка и не результат H1–H3.

## Что проверено

Reference копируется и проверяется до создания artifacts/контейнеров и после join/cleanup перед receipt. Native binary должен совпадать с reference.Path. Compose монтирует оригинальный SDK executable read-only в /arr-k6 и захватывает пять imported JS files до/после исполнения. Entry point, command, private ns endpoint и relay readiness выбираются согласованно. SDK executable остаётся внешней явно указанной зависимостью; base container image не доказывает его происхождение.

Отдельные native_monotonic_functional_execution / owned_compose_monotonic_functional_execution и clock_source не проходят legacy receipt schemas. Raw source/binding имеют отдельные имена; общий phase monitor получает только уже связанный host anchor и conditional interval width. Прерывание сохраняет aborted receipt и not-attempted события, joins выполняются до закрытия файлов. Неизвестные producer records отвергаются.

| Фактический запуск | Наблюдение | Результат |
|---|---|---|
| Native API / CLI | По89client events и89router terminals,14payload hashes | Completed, raw/structured source/summary/clock/config/seed audit |
| Native CLI SIGINT | 0client records,12payload hashes, binding и planned timeline сохранены | Aborted, child joined, терминалы не синтезированы |
| Compose API | planned390/actual325/drops65/gap0,58payload hashes | Completed; client/router/physical reconciliation PASS; generator quality FAIL |
| Compose CLI | planned390/actual359/drops31/gap0,58payload hashes | Completed; client/router/physical reconciliation PASS; generator quality FAIL |
| Compose CLI SIGINT | 103clients,57payload hashes | Aborted, partial records сохранены, cleanup подтверждён |
| Compose state/state/stop/start | planned900/actual855/drops45/gap0;855router attempts,851physical terminals; два boot domains replica-4 | Все четыре measurement actions applied; reconciliation UNKNOWN: четыре attempted requests без physical terminal. Graceful boot-stream closure PASS; generator quality FAIL |

Последняя строка не получает полную event completeness: попытка отправки к недоступному upstream не доказывает принятие запроса репликой. Существующий reconcile_events сохраняет UNKNOWN и четыре request IDs; это ограничение входит в evidence, а не скрывается успешным exit runner. Functional receipt во всех случаях physical_complete=false.

Независимый `tests.monotonic_run_check` проверяет новые schemas, все flat SHA-256, immutable byte inventory до/после audit, source/reference/three-probe interval, exact config/load projection, seed/class/request IDs, raw/structured stream и summary. Compose дополнительно проверяет captured imports, read-only SDK mount, inspected commands/settings, ownership ledger, boot/request reconciliation и отсутствие ресурсов на том же daemon. Прерывание допускает отсутствие client-events только при count=0 и фактически отсутствующем файле. Полный scientific verifier этим fixture checker не заменяется.

Во всех трёх завершённых Compose fixtures зарегистрированы dropped iterations; качество заданной нагрузки FAIL, хотя process/control lifecycle завершился. Functional fixture использует16VU и общий CPU0, не нормативную ресурсную изоляцию. Не использовать эти runs как valid pilot/calibration и не повторять их до нуля drops ради положительного вывода. Default Compose regression также сохранила invalid receipt после Docker metadata deadline: planned390/actual317/drops73; exit k6=0 и cleanup verified не превращают receipt в completed. Вторая отдельная default Compose control-попытка v2 также invalid: failed runtime collection/Docker deadline, k6 прерван exit105, artifact_io_success=false; cleanup_verified=true. После двух invalid local Compose controls повторения прекращены; причина нестабильности metadata/collection ещё не установлена. Native stock API/CLI/SIGINT regression прошла отдельно; полную локальную default Compose regression не объявлять PASS.

## Воспроизведение и данные

Фактические local roots под ignored experiment-data/functional:

- monotonic-native-coordinator-20261023/{native-api,native-cli,native-cli-cancel};
- monotonic-compose-coordinator-20261023;
- monotonic-compose-coordinator-{cli,cli-interrupt,faults}-v2-20261023;
- legacy-native-coordinator-regression-20261023 — PASS default native regression; legacy-compose-coordinator-regression{-v2}-20261023 — обе invalid default Compose attempts;
- monotonic-coordinator-image-20261023 — исходный build command/stdout/stderr/image ID;
- monotonic-coordinator-checks-20261023 — проверочные logs/source snapshot/manifest/checksums.

App image actual ID sha256:237df38cd4d2d0a76f3cbd38bc45c2a0a74cafea845eab58876b337976f05efd; SDK executable aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14 и descriptor из calibration/k6-clock-tool-release-20261023. Это локальная сборка из рабочей копии, не committed-source attestation. Ошибки driver preserved: первая shell command потеряла arguments; следующий CLI preflight получил image tag вместо обязательного sha256 ID. Они не создавали успешных runs; новую попытку запускали в отдельном v2 path. Raw предыдущих проверок не исправлялись.

Пример из WSL/Linux с новым output path, pinned Go1.27.2:

```bash
CGO_ENABLED=1 ARR_MONOTONIC_K6_BINARY="$PWD/experiment-data/calibration/k6-clock-tool-release-20261023/k6-clock-spike" ARR_EXPERIMENT_BINARY="$PWD/tmp/experiment-monotonic-coordinator-20261023" ARR_MONOTONIC_RUN_FIXTURE_DIR="$PWD/tmp/new-sdk-native" go test -race ./internal/experiment -run '^TestNativeMonotonicCoordinatorLive$' -count=1 -v
CGO_ENABLED=1 ARR_MONOTONIC_K6_BINARY="$PWD/experiment-data/calibration/k6-clock-tool-release-20261023/k6-clock-spike" ARR_COMPOSE_APP_IMAGE=sha256:237df38cd4d2d0a76f3cbd38bc45c2a0a74cafea845eab58876b337976f05efd ARR_MONOTONIC_COMPOSE_RUN_FIXTURE_DIR="$PWD/tmp/new-sdk-compose" go test -race ./internal/experiment -run '^TestRunMonotonicComposeLive$' -count=1 -v
python -m tests.monotonic_run_check --input tmp/new-sdk-compose --compose --verify-daemon
```

CLI fixtures дополнительно требуют ARR_COMPOSE_RUN_MODE=cli или cli-interrupt, ARR_COMPOSE_EXPERIMENT_BINARY с текущим CLI; faults выбирает process/state fixture. В Windows offline Python audit передать explicit --reference-root experiment-data/calibration/k6-clock-tool-release-20261023; recorded WSL paths не переписываются.

Локальный каталог manifests/t16-monotonic-coordinator-20261023.json:585files/94908226bytes, SHA-256 d8419b3f56a6197fbd3aec60b03b750ace44d8b9485dc8d1f387b3c73712e2cf. Все listed bytes/hashes повторно сверены; рядом .sha256. Initial running-suite snapshot сохранён отдельно от completed logs/report. Каталог включает обе invalid default attempts, SDK reference dependency и исходную compiled CLI; это storage integrity, не source/scientific attestation.

## Последующая локализация collector failure

Из invalid default v2 извлечён единственный invalid_runtime_response: сохранённый HTTP200 body прошёл **production Go decodeRuntimeReply** на exact saved resources. Before-container inspection присутствует, after отсутствует. Следовательно, общий failure label не доказывает некорректный HTTP payload: отказ локализован на post-response inspection. Данные/исходный diagnostic test/log/manifest/SHA сохранены в functional/runtime-post-inspect-diagnostic-20261023; исходный raw не переписан. Причина задержки конкретного Docker command окончательно не доказана.

Отдельная ограниченная control-plane проба functional/controlplane-inspect-probe-20261023: fresh owned container **не запускался**, network=none,8paired samples, порядок CLI/API перемешан seed123. Одинаковые daemon/container/image/created identities проверены каждым способом. CLI info+inspect:median553744323.5ns,range493136181–581097077; API fresh local sockets /info+/containers/{id}/json:median17035924ns,range14346880–21975829. Original source/raw/report/manifest/SHA сохранены, owned container removal independently read back. Это свидетельство накладных расходов на данном хосте, не доказательство causal timeout, устойчивого headroom или калибровки алгоритмов. Production transport/timeouts/ownership checks не менялись.

При review усилен fixture audit: exact planned timeline сверяется существующим verify_timeline, initial boots — по IDs/count/run/phase. На actual normal/cancel/fault raw эти проверки прошли. Default Compose failures и generator drops остаются открытыми ограничениями; их нельзя скрыть успешными unit tests или последующим CI.

## Граница приёмки

Schemas/negative preflight/deployment/readiness/import tests и actual native/Compose SDK paths прошли; Go full tests/vet/build, Linux full+consumer race и365Python tests (2Windows skips) PASS, logs в checks manifest. Два local default Compose controls invalid и сохраняют этот статус отдельно от успешных SDK fixtures. CI188f9c8 / [39990199002](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39990199002) all3SUCCESS относится к предыдущему relay milestone; новый CI проверяется отдельно. CI добавляет SDK coordinator API/CLI/SIGINT и independent audit, default fixtures остаются.

Далее интегрировать новый mode в general verifier/retention/source/runtime/canonical readers и batch source registration. Они ещё не принимают новый receipt; fixture inventory использует явно storage-only verify_receipts=false с отдельной schema/hash проверкой. Не объявлять этот обход scientific seal. После reader integration — нормативная direct calibration, headroom, warmup и ограниченный matched pilot. C_ref=null, absolute accuracy/drift bound и native H2 precision не подтверждены. H1/H2/source/resource/science flags false/null. Независимой резервной копии нет по решению автора; T15 не закрыт. Main series требует prerequisite gates/freeze и отдельного бюджета.
