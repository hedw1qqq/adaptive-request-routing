# T14 — native functional run coordinator

11.10.2026. [ADR0017](../adr/0017-native-run-coordination.md). `RunNative` и `experiment run-native` объединяют boot/readiness checks, initial-state ACK, native k6, measurement barrier и state timeline на caller-owned endpoints. Process faults, owned Compose/Docker producer, repeats, resource sampling и T15 seal ещё требуются.

## Проверенная граница

Pure resolution consistency и strict config/load schemas предшествуют directory creation и admin commands. CLI: purpose=functional, общий deadline<=15min, admin timeout<=5s, общий byte budget с резервом16KiB для receipt. Новый каталог создаётся эксклюзивно, родитель существует; overwrite/resume/delete нет. Admin targets — strict array объектов id/origin; case aliases отвергаются до IO. Пример элемента: `{"id":"replica-1","origin":"http://127.0.0.1:9002"}`; необходим весь набор ID из resolution и действительные origins.

Initialize/record failure предотвращает k6 launch; producer/event error отменяет зависимую работу и joins child/listener/controller до Sync/Close. Parent cancellation сохраняет not-attempted rows, возвращает nonzero и aborted receipt. Files ограничены whitelist/общим budget, hashes рассчитываются streaming после закрытия writers. Final receipt публикуется эксклюзивно после Sync через hard link; unsupported filesystem/IO failure возвращаются как ошибка, partial files сохраняются. Crash durability каталога и научный seal этим не доказаны. Неудалённый после успешной публикации pending hard-link может остаться как identical alias; его cleanup failure не противоречит published status.

## Реальная проверка и дефекты

Linux pinned k6 2.3.0, actual HTTP router с routing и четыре fresh bounded replicas на каждый режим. `TestNativeRunLive/api` и `/cli` проходят под race; CLI использует compiled executable. По1s warmup/2s measurement,30rps/4fixedVU, fault@measurement0. В каждом запуске89actual client events совпали с89router terminals, routing.Inflight=0; сохранены13payloads,4boot observations и5applied timeline rows. Python независимо проверил schemas, equality stream/raw stdout, counts/run IDs и каждый SHA256. Третья fresh fixture `/cli-cancel` посылает actual SIGINT во время3s warmup: CLI выходит с code1 после join, partial aborted receipt и not-attempted measurement fault сохраняются. Это correctness evidence, не сравнение алгоритмов.

Первый CLI выявил ошибочный completion gate: host joined completion сравнивался с estimated midpoint конца measurement как с точным временем. Conditional lower также отвергла штатный k6 exit после последней итерации (terminal offset2.980s при nominal3s). Теперь relation before/inside/after conditional interval только diagnostic, measurement_completion_verified=false. Полнота measurement window проверяется отдельно общим runner/T15. Ошибочные artifacts сохранены в tmp/native-run-cli-20261011 и tmp/native-run-corrected-20261011, исправленные — tmp/native-run-diagnostic-20261011; generated files не входят в Git.

RED→GREEN: case alias ID в admin array принимался decoder и достигал artifact creation. Каждый element теперь проходит exact struct-key decoder; ID/ORIGIN negatives проверяют отсутствие каталога. Также проверены missing/null resolution fields, config/phase mismatch, unsupported process faults, wrong targets, existing directory, initial failed ACK, warmup cancellation с planned event, byte overflow, exclusive publication/hash/late-write и запрет scientific flags в receipt schema.

## Воспроизведение

Из корня checkout с pinned k6 и Python dependencies requirements/schema.lock:

```text
go build -o tmp/experiment ./cmd/experiment
ARR_K6_BINARY=<absolute k6 path>
ARR_EXPERIMENT_BINARY=<absolute tmp/experiment path>
ARR_NATIVE_RUN_FIXTURE_DIR=<new fixture root>
go test -race ./internal/experiment -run NativeRunLive -count=1 -v
python -m tests.native_run_check --input <fixture root>
```

ARR_* — environment variables; PowerShell использует `$env:ARR_K6_BINARY=...`. Absolute paths исключают различие cwd тестов и command. Родитель tmp должен существовать; повтор использует новый fixture root. CI выполняет обе успешные ветви, SIGINT и Python checker; all-Go suite пропускает live fixture без заданного executable. Latest fixture root: tmp/native-run-final-20261011. Unix SIGINT test явно skipped на Windows.

Локально прошли Windows all-Go tests/vet/build, Linux all-Go race и внешний consumer; Python26unit tests. Hosted CI указывать только после завершения по точному commit.

Execution-receipt: schema1/protocol2/kind native_functional_execution, completed/invalid/aborted, science/precision/physical/resource flags=false. Это не manifest.json, freeze, calibration или H1/H2 gate. T14 In Progress, T15 Todo.
