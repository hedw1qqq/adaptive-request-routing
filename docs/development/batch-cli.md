# Подготовка и запуск batch через CLI

13.10.2026, T14 / ADR0022. Требуются Go/Python toolchain.lock, schema dependencies и Docker Linux engine. `batch-plan` только рассчитывает frozen schedule; `run-batch` исполняет functional runs. Main study и scientific eligibility пока не поддерживаются.

## Inputs и guards

Оба command принимают --limits (strict JSON с пятью обязательными полями BatchLimits). Canonical mode использует --delay-config/--cpu-config, repeated --select CellKey:Block и те же plan flags, что `plan`/`resolve-job`. Выбирается весь paired group, не отдельные алгоритмы. Registered mode берёт параметры/источник E09 из --registration, budget overrides запрещены. Functional mode принимает repeated --fixture-resolution; canonical templates/select/plan flags смешивать нельзя. Короткая fixture не становится E01 main data.

`run-batch` требует saved --expected-schedule и пересобирает schedule из inputs: нормализованное typed JSON equality, включая jobs/order/seeds/phases/limits/template hashes/registration. Форматирование файла может отличаться. При mismatch не создаётся output. Каждый config проходит pure Compose projection и per-run dynamic receipt-reserve gate до первого run. Проверки HostConfig/readiness/startup внутри actual run остаются отдельными.

Explicit --batch-id/--output/--purpose functional/--context/--app-image/--aux-cpus обязательны. Image должен быть уже собран и inspected; image ID не clean-source proof. Overall --timeout по умолчанию30m, допустим<=2h и должен покрывать conservative worst_wall_ms с двумя возможными attempts. Per-run/cleanup/storage берутся исключительно из --limits. Runtime сохраняет exclusive directory, schedule/ledger/receipts, fresh run/project IDs; SIGINT/SIGTERM прекращает dispatch и передаётся owned teardown. CLI пока не задаёт external-exclusion classifier: неизвестные failures fatal без repeat. Stdout содержит доступный receipt, nonzero exit означает invalid/aborted. Raw прошлых attempts не перезаписывается.

Опциональный `--monotonic-k6 <absolute SDK executable>` выбирает explicit SDK source по [ADR0060](../adr/0060-monotonic-sdk-batch-source.md). Binary и соседний original report.json проверяются до output; reference фиксируется в parent и проверяется после joined execution до final status. Parent имеет kind=functional_monotonic_batch_execution и clock_source=k6_go_monotonic_spike_v1; все children обязаны иметь тот же exact reference и SDK mode. Без флага остаётся stock kind. Schedule, workload, budgets и scientific flags не меняются; смешение modes не допускается. Для short two-run SDK fixture independent audit: `python -m tests.batch_check --input <batch> --monotonic --verify-daemon` (и `--interrupt` для SIGINT). General reader: `python -m scripts.batch_verification audit --input <batch>`; полный source proof требует отдельные explicit app/runner/SDK evidence roots.

## Пример short fixture (PowerShell из корня checkout)

Каждый запуск использует новый output и input directory. Указать актуальные local context и inspected app image ID. Limits ниже — functional budget, не результат измерения capacity. Synthetic config содержит C_ref=1000 и CPU0.

```powershell
go build -o tmp/experiment.exe ./cmd/experiment
$taskID = 'functional_' + [Guid]::NewGuid().ToString('N').Substring(0,12)
$taskInputs = Join-Path (Get-Location) "tmp/$taskID.inputs"
New-Item -ItemType Directory -Path $taskInputs | Out-Null
$taskEncoding = [Text.UTF8Encoding]::new($false)
$taskResolution = & ./tmp/experiment.exe resolve --config examples/functional-compose.json --run-id $taskID --endpoint http://router:8080/v1/work --warmup-seconds 1 --drain-seconds 5
if ($LASTEXITCODE -ne 0) { throw 'resolve failed' }
[IO.File]::WriteAllText((Join-Path $taskInputs 'resolution.json'), ($taskResolution -join [Environment]::NewLine), $taskEncoding)
$taskLimits = @{run_timeout_ms=300000; cleanup_timeout_ms=180000; per_run_artifact_bytes=67108864; wall_budget_ms=3600000; artifact_budget_bytes=314572800}
[IO.File]::WriteAllText((Join-Path $taskInputs 'limits.json'), ($taskLimits | ConvertTo-Json), $taskEncoding)
$taskCommon = @('--fixture-resolution', (Join-Path $taskInputs 'resolution.json'), '--fixture-resolution', (Join-Path $taskInputs 'resolution.json'), '--limits', (Join-Path $taskInputs 'limits.json'))
$taskSchedule = & ./tmp/experiment.exe batch-plan @taskCommon
if ($LASTEXITCODE -ne 0) { throw 'batch-plan failed' }
[IO.File]::WriteAllText((Join-Path $taskInputs 'schedule.json'), ($taskSchedule -join [Environment]::NewLine), $taskEncoding)
# Set these to verified local values, not placeholders, before executing.
$taskDockerContext = '<local-context>'
$taskAppImage = 'sha256:<inspected-image-id>'
$taskOutput = Join-Path (Get-Location) "tmp/$taskID"
& ./tmp/experiment.exe run-batch @taskCommon --expected-schedule (Join-Path $taskInputs 'schedule.json') --output $taskOutput --batch-id $taskID --purpose functional --timeout 1h --context $taskDockerContext --app-image $taskAppImage --aux-cpus 0
if ($LASTEXITCODE -ne 0) { throw 'batch invalid/aborted; inspect retained receipt' }
.venv/Scripts/python.exe -m tests.batch_check --input $taskOutput --verify-daemon
```

В этом примере два lifecycle runs одного config; это не matched DAE/no_age исследование. `tests.batch_check` проверяет ровно one-block/two-run fixture. Для interrupted fixture используется --interrupt. При чтении POSIX artifacts через UNC/archive указать --recorded-root с исходным absolute POSIX batch path; все IO остаются внутри --input, mapping проверяет только recorded directory identity и не является source-path proof.

Canonical planning пример: `experiment batch-plan --delay-config <common-default-template.json> --select delay/E01:2006 --limits <limits.json>`. Group содержит4methods включая no_age. Нельзя подавать short functional config как canonical template. Для запуска нужны те же inputs, expected schedule и достаточный bounded timeout. Научные gates и согласование main budget отдельны.

## Проверки этой ревизии

Dry CLI tests: whole canonical group/no_age, separate fixture kind, mixed flags, strict duplicate/alias/trailing/oversize JSON, mismatch и wall guard до IO. Review P2 (second invalid projection и недостаточный receipt reserve128replicas) воспроизведены RED→GREEN; preflight теперь проверяет все resolutions и общий pure reserve validator.

Actual compiled Windows CLI: exit0,390/390client events,37payload hashes на каждый run и independent ledger/raw/daemon audit. Linux compiled CLI + Go race harness: real SIGINT во втором run, PASS151.77s, completed390/aborted127clients,36hashes canceled run, verified cleanup; audit через explicit POSIX→UNC mapping прошёл. Source image f8bbacfa… старый dirty build, source_verified=false. Normal binary был собран до исправления только preflight P2; actual SIGINT binary — после. Hosted CI компилирует новую ревизию целиком отдельно; не переносить success старого c5f31c3 на текущий commit.
