# Один owned Compose run через CLI

`experiment run-compose` вызывает RunCompose: fresh project и порты → exact config → startup/boot/ACK → producer/clock/events → joins/collect/cleanup → hashed execution receipt. State и process stop/start events сохраняются; native loader остаётся state-only. Batch/repeats и T15 seal — следующий шаг. Пока поддержан только purpose=functional; C_ref, source/runtime/precision/measurement-completion gates этой командой не подтверждаются.

## Чистый checkout: короткая функциональная проверка

Нужны pinned Go/Python из toolchain.lock, Docker Linux engine и установленные requirements/schema.lock. Команды ниже — PowerShell, выполнять из корня checkout. `examples/functional-compose.json` содержит synthetic C_ref=1000, общие CPU0, 3s/30rps и 16VU; это smoke config, не preregistered E01. Resolve добавляет preconditioning и warmup, поэтому общее число событий не равно только 3×30. Для output используется новый каталог, существующий не перезаписывать.

```powershell
New-Item -ItemType Directory -Path tmp -Force | Out-Null
$taskDockerContext = (docker context show).Trim()
$taskImages = Get-Content infra/images.lock.json -Raw | ConvertFrom-Json
foreach ($taskImageName in @('k6', 'prometheus', 'grafana')) {
    docker --context $taskDockerContext pull --platform linux/amd64 $taskImages.images.$taskImageName.reference
    if ($LASTEXITCODE -ne 0) { throw 'Pinned image pull failed' }
}
docker --context $taskDockerContext build --platform linux/amd64 --build-arg "GO_IMAGE=$($taskImages.images.builder.reference)" --build-arg "RUNTIME_IMAGE=$($taskImages.images.runtime.reference)" -t adaptive-request-routing:local .
if ($LASTEXITCODE -ne 0) { throw 'Application image build failed' }
$taskAppImage = (docker --context $taskDockerContext image inspect --format '{{.Id}}' adaptive-request-routing:local).Trim()
go build -o tmp/experiment.exe ./cmd/experiment
if ($LASTEXITCODE -ne 0) { throw 'Runner build failed' }
$taskRunID = 'functional_' + [Guid]::NewGuid().ToString('N').Substring(0, 12)
$taskResolution = & ./tmp/experiment.exe resolve --config examples/functional-compose.json --run-id $taskRunID --endpoint http://router:8080/v1/work --warmup-seconds 1 --drain-seconds 5
if ($LASTEXITCODE -ne 0) { throw 'Resolution failed' }
$taskResolutionPath = Join-Path (Get-Location) "tmp/$taskRunID.resolution.json"
[IO.File]::WriteAllText($taskResolutionPath, ($taskResolution -join [Environment]::NewLine) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
& ./tmp/experiment.exe run-compose --resolution $taskResolutionPath --output "tmp/$taskRunID" --context $taskDockerContext --app-image $taskAppImage --purpose functional --aux-cpus 0 --timeout 5m --cleanup-timeout 3m
if ($LASTEXITCODE -ne 0) { throw "Execution failed; retain tmp/$taskRunID for diagnostics" }
python -m tests.compose_run_check --input "tmp/$taskRunID" --verify-daemon
if ($LASTEXITCODE -ne 0) { throw 'Independent audit failed' }
```

Linux использует те же flags и ELF binary (`go build -o tmp/experiment ./cmd/experiment`), JSON redirect без BOM. UID/GID по умолчанию — host nonroot user, иначе65532; задаются --uid/--gid при необходимости. Application image ID — обычный `.Id`, не platform child digest. Source proof всё ещё false даже для успешной локальной сборки; T15 не должен принимать build tag за attestation.

## Контракт и завершение

Краткий **functional E11 class check** использует тот же build/run/audit workflow выше, с производным config:

```powershell
$classConfig = Get-Content examples/functional-compose.json -Raw | ConvertFrom-Json
$classConfig.experiment_id = 'functional_e11_class'
$classConfig.scenario = 'E11'
$classConfig.workload.distribution = 'mixture'
$classConfig.workload.short_ms = 5
$classConfig.workload.long_ms = 105
$classConfig.workload.long_fraction = 0.05
$classConfig.arrivals.reference_capacity_rps = 100
$classConfigPath = Join-Path (Get-Location) 'tmp/functional-e11-new.json'
if (Test-Path -LiteralPath $classConfigPath) { throw 'Use a fresh config path' }
[IO.File]::WriteAllText($classConfigPath, ($classConfig | ConvertTo-Json -Depth 30), [Text.UTF8Encoding]::new($false))
```

Подставить этот config в `resolve`, оставить3s stage/30rps из example и requested warmup1s; `run-compose` purpose=functional/timeout5m, затем обычный independent audit. C_ref=100 — functional placeholder, не calibration. После terminal receipt `analysis.run_inputs.analyze_run(root)` даёт physical_classes; premature live raw не анализировать. Startup/collection/cleanup входят в wall budget сверх4s traffic; aborted attempts сохранять отдельно, не считать successful repeats. Это проверка pipeline, не canonical300s E11/pilot/main. Class/clock semantics — [ADR0049](../adr/0049-physical-class-diagnostics.md); фактические два attempts22.10 — PROJECT_STATUS.

Required: resolution/output/context/app-image/purpose=functional/aux-cpus. Optional source-root default `.`, aux-memory-mb512/aux-gomaxprocs1, uid/gid, timeout5m, admin-timeout1s, docker-timeout5s, cleanup-timeout3m, artifact-budget-bytes64MiB. Timeouts ограничены как в RunCompose. Images читаются из строгого infra/images.lock.json schema1/linux-amd64: unknown/case aliases/duplicate keys/не pinned reference отклоняются. Auxiliary requests относятся к relay/diagnostics, app scientific settings берутся только из Config.

Project name random arr-run12hex; host ports distinct и зарезервированы вместе, освобождаются перед RunCompose. Bind race — invalid без нового port/project retry. Actual ports и full identities сохраняются в compose/admin/ownership artifacts. Владелец не удаляет чужие IDs или внешнее поколение процесса.

По ADR0026 generator читает owned `input/load` copies core.mjs/workload.mjs, а не изменяемый checkout bind. До Create сохраняются private scripts и generator-source-before.json; после cleanup — generator-source-after.json с проверкой неизменности. Каждый script≤1MiB/nonempty/regular; source_root служит только источником начальной копии. Payload budget включает private scripts, readable copies отдельно bounded2MiB; staging/input hard quota пока не подтверждена. Copy mismatch/IO — fatal ErrRunArtifacts, не scientific external_invalid.

При failure после artifact ownership CLI печатает JSON receipt в stdout и возвращает nonzero; error — stderr. Ctrl+C/SIGTERM проходят через signal-aware main, сохраняют partial aborted receipt и независимый cleanup. Нельзя hard-kill CLI и считать cleanup verified. Timeout execution плюс две отдельные collection/deletion стадии могут занять до timeout+2×cleanup-timeout, дополнительно producer Close имеет собственный bounded budget. Payload budget не filesystem quota для staging.

Prometheus config: hashed private payload0600 и отдельная input copy0644 для UID65534; bind read-only. Сохранение raw/settings/startup и статус completed не разрешают H1/H2 claims. Все scientific/source/resource/physical/measurement-completion flags=false. [API evidence](t14-compose-run-verification.md), [план](../architecture/compose-execution-plan.md).

Opt-in compiled tests: ARR_COMPOSE_EXPERIMENT_BINARY + RunComposeLive mode cli/cli-interrupt (Unix SIGINT). Использовать свежие directories. Independent audit для mode cli — normal; cli-interrupt — interrupt. Negative flags/lock/ports и process-event loader проверяются unit/race suite.

Локальная проверка12.10: compiled normal383events/147.32s, Linux SIGINT68events/72.16s, POSIX corrected390/72.56s; independent hashes/identity/raw/daemon absence passed. Новый example также запущен: tmp/functional_1f7511953524,390events/37hashes, independent audit passed. Это функциональные fixtures на прежнем app image, source proof false; не результат исследования. Linux umask077 regression RED→GREEN: explicit Chmod0644 всех не секретных input copies сохраняет читаемость для разных container UIDs, private payload0600 не меняется. CI compiled cases проверяются отдельно по pushed commit.
