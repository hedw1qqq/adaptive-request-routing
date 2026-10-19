# T15 — pure bulk compiler replay

19.10.2026. [ADR0036](../adr/0036-bulk-compiler-replay.md), пункт2 [provenance plan](../architecture/plan-provenance-plan.md). Этот документ фиксирует pure compiler step до bridge; сама pure CLI не подтверждает source provenance. Последующий [source-bound bridge ADR0037](../adr/0037-source-bound-compiler-audit.md) и [actual evidence](t15-source-compiler-verification.md) реализованы отдельно.

## API и CLI

Внутренний `ReproduceBatch` принимает exact snapshot file bytes, captured typed schedule, ordered coordinates/run IDs и optional VerifiedRegistration. Он заново вызывает production BuildPlan/NewPreparedBatch/Resolve, сравнивает полный plan/schedule и exact snapshot/registration/template hashes, выдаёт все requested resolutions. Requests уникальны по run_id,≤2 per job/≤1476, invalid indices/IDs rejected. Пустой список даёт JSON resolutions=[] для canceled-before-dispatch. Endpoint фиксирован существующим PreparedBatch.Resolve. API не выполняет IO/HTTP/Compose/generator действий.

```powershell
go build -o tmp/experiment.exe ./cmd/experiment
tmp/experiment.exe reproduce-batch --inputs <batch-inputs.json> --schedule <batch-schedule.json> --requests <requests.json>
tmp/experiment.exe reproduce-batch --inputs <batch-inputs.json> --schedule <batch-schedule.json> --requests <requests.json> --registration <captured-registration.json> --registration-evidence-root <original-evidence-directory>
```

requests.json — array объектов с обязательными block_index/job_index/run_id, unknown/duplicate/null/missing required fields запрещены. Snapshot≤8MiB с LF; schedule/requests≤1MiB каждый; response≤64MiB. До успешной validation result не выводится; output IO error/short write — ошибка. Result содержит schema1/protocol2/kind=protocol2_compiler_replay, full plan/schedule и ordered request/resolution pairs; source_verified/research_results/execution_authorized всегда false. Использование произвольного binary не превращается в доказательство source.

LoadRegistrationWithEvidence(path, directory) разделяет captured registration file и scoped pilot references. Полная существующая validation/hashing сохранена, большой raw не нужно копировать к временной metadata. Legacy LoadRegistration(path) продолжает использовать directory(path). Registration загружается один раз перед pure replay, её private exact bytes должны совпасть с snapshot. Budget replay не принимает registration; registered требует её.

Metadata caps выше не являются квотой больших referenced raw: общий Go loader хеширует regular files потоково. Их aggregate files/bytes и wall deadline должен проверять вызывающий source bridge; standalone CLI не доказывает такое выполнение бюджета. Functional checker использует bounded subprocess с deadline30s, следующий provenance bridge обязан сохранить explicit bounds.

## Проверки

- Go pure/CLI tests прошли RED→GREEN. Budget/default+nondefault registered, fractional Cref1000.5, deterministic repeated output и caller immutability, missing/foreign registration bytes, rehashed plan/template, schedule order/budget/descriptor drift, duplicate/invalid/excess requests, empty zero-dispatch, JSON unknown/duplicate/missing/null проверены.
- Полный protocol2 при n20: **738jobs/1476resolutions**, serialized response **6358703bytes** в synthetic metadata test. Это не исполнение этих jobs и не нагрузочный эксперимент.
- Windows `go test ./...`, `go vet ./...`, `go build ./...` PASS; Linux `go test -race ./... -count=1` PASS. Python188 unit tests OK (1 Windows directory-symlink privilege skip); production Python verifier semantics не менялись.
- Read-only whole-boundary review не нашёл конкретных P1/P2; focused replay tests reviewer выполнил независимо.

## Cross-language и actual executable evidence

Новый `tests.compiler_replay_check` берёт actual Go-emitted synthetic batch fixtures, сначала проверяет batch join, затем вызывает CLI и сравнивает full plan/schedule/every assigned resolution с captured/ledger data. Source batch inventories одинаковы до/после. CI выполняет этот checker на собранном cmd/experiment.

Linux race export tmp/t15-bulk-compiler-race-20261019 проверен Windows Python с explicit recorded-root mapping. Локальные binaries: tmp/t15-compiler-replay-20261019/experiment.exe и tmp/t15-compiler-replay-linux-20261019/experiment. Actual CLI subprocess outputs Windows и Linux побайтно одинаковы:

| Synthetic case | Plan jobs / requested resolutions | Response bytes | Response SHA256 |
|---|---:|---:|---|
| canonical-repeat |468 /6 |224550 |d4ca9a150a07d1617d42550d1518cf77e35dbd5e2fcdb74ea7308177dd5465ab |
| registration-default-batch |468 /0 |202684 |e18b751458e62425348fde1c83fe61842209101408c2f56d291bc9ca3ec2b3d8 |
| registration-pilot-batch |468 /0 |203224 |a2dde7684f5d7f04eceba860514598771e80ae14bad8724e253af0e34d01717d |

Windows artifacts: tmp/t15-compiler-replay-20261019/race-input-check; Linux: tmp/t15-compiler-replay-linux-20261019/check. Сохранены exact stdout/stderr и summaries. Registered cases — synthetic zero-dispatch/aborted fixtures, не выполненный pilot. Binaries собраны из worktree: эти проверки не committed-source proof, science false.

Предыдущий24fb21f / CI39148166095 все3 jobs SUCCESS. CI текущего milestone проверяется после push отдельно. T14/T15 In Progress. Следующий шаг — source-bound bridge: committed Git snapshot, locked native compiler/recompiled executable, full response/raw join и proof late guards. После остальных T15 prerequisites — аналитика T17/интеграция T18/calibration T16; main budget отдельно.
