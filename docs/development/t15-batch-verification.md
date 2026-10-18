# T15 — batch audit и immutable attempt index

18.10.2026. Реализован batch этап [ADR0034](../adr/0034-native-and-batch-verification.md). T15 In Progress: downstream canonical materialization ещё должно использовать проверенный join; compiler/registration/precision и научные prerequisites отдельны.

## Команды и контракт

```powershell
.venv/Scripts/python.exe -m scripts.batch_verification audit --input tmp/compose-batch-normal-20261012 --output tmp/new-batch-index
.venv/Scripts/python.exe -m scripts.batch_verification verify-index --input tmp/new-batch-index
```

`audit` возвращает exit1 при любом FAIL, но сохраняет диагностический index, если IO/budgets допускают публикацию. UNKNOWN не становится scientific PASS; research/H1/H2/scientific_eligibility_verified false всегда. Destination новый, вне raw; overwrite запрещён. Defaults10000 files/1GiB raw/200000 aggregate records, maxima100000 files/1TiB/10000000 records; schedule/plan≤8MiB, ledger assignment≤64KiB/остальные rows≤4KiB, весь index≤64MiB.

Для canonical schedule передать `--canonical-plan <full-plan.json>`. Проверяются metadata/counts полного protocol2 плана, полные ordered selected groups, job/plan/template hash в assignments и retained resolution/config/load/receipt identity. Точные bytes плана копируются в frozen-plan.json и входят в checksum. Это **binding, не аттестация происхождения**: plan_provenance UNKNOWN до compiler/registration/freeze evidence. Без отдельного плана canonical_plan_binding UNKNOWN; функциональный fixture не получает canonical identity.

`--recorded-root` задаёт исходный абсолютный Windows/POSIX путь при переносе raw/UNC/WSL. Directory из ledger только сравнивается, не используется для IO. Общие `--source-build-root`, `--source-binary-root`, `--source-runner-root`, `--source-repo`, `--source-go` передаются существующему verify_run для каждого run. Source proof не выводится из batch verdict.

## Сохранение attempts и ошибок

batch-index.json содержит оба разрешённых attempts каждого scheduled block и все job slots: scheduled_unassigned, assigned_no_terminal, finished, not_attempted. Attempts: not_started, not_needed, incomplete, observed, external_invalid, fatal, aborted. Каждый run имеет coordinates/project/receipt hash, canonical job при наличии и отдельный verify_run report. Полный повтор начинается с job0/fresh identities; методы invalid attempt не смешиваются с повтором. `analysis_selected=false` для всех attempts.

Root receipt/schedule/ledger закрыты по текущим Go DTO. Проверяются serial order, counts, limits, hashes, phase projection, full-block skip/repeat, two-invalid stop и aborted prefixes. До первого assignment ленивый ledger может отсутствовать только при нулевых counters. Cancel перед block summary оставляет incomplete attempt; summary не выдумывается. Fatal/missing receipt/IO/cancel не становятся external exclusion. External verdict хранится как claim с UNKNOWN evidence.

Batch сначала безопасно хеширует bounded tree (`inventory(..., verify_receipts=False)`, receipt_identity=null); root и дочерние receipts проверяются отдельно. Malformed child/missing payload/hash mismatch не убирают остальные runs. Поздняя ledger error сохраняет разобранные assignments. Строгий default inventory для archive/restore/seal не меняется. Batch integrity — совпадение файлов до/после; nested receipt errors видны в run_binding/run_quality/per-run gates.

Output: batch-index.json/checksums.sha256 и optional frozen-plan.json. Atomic no-replace publisher переиспользован, raw неизменяемы. `verify-index` проверяет members/checksums/bounds/metadata types, scope=storage_integrity_only; он не аутентифицирует автора и не заменяет повторный audit raw. Index хранить вместе с raw archive во внешнем приватном хранилище, связь — input_inventory_sha256. Второй архиватор не создан.

## Фактические offline результаты

Без новых нагрузочных экспериментов из сохранённых raw созданы финальные reviewed index-каталоги:

| Raw → index в tmp/ | Ledger/binding | Качество runs |
|---|---|---|
| compose-batch-normal-20261012 → t15-batch-index-normal-reviewed-20261018 | PASS; observed + not_needed;2 runs | Один390/390/0drops, другой389/390/1drop: run_quality FAIL |
| compose-batch-interrupt-20261012 → t15-batch-index-interrupt-reviewed-20261018 | PASS; fatal + not_started;2 runs | Первый389/390/gap1/0drops; второй aborted, summary counts null, execution/timeline FAIL |
| batch-cli-normal-20261013 → t15-batch-index-cli-reviewed-20261018 | PASS; observed + not_needed;2 runs | Оба390/390/0drops; run_quality UNKNOWN из-за независимых prerequisites |

Storage PASS, исходные inventories совпали до/после. Input inventory SHA соответственно: `ee7b6b7c1dff2489fd2a7d5fb45f592c7169fe307b104350569ac99ef36b70c8`, `d5e97c23bf367604d63e140198d9ecdf7b2217a78c854d7ca8bac1a6195a0806`, `861b705e531cce8e33283af001c138de8d56c05ef2f96ca7a688e71ac82ad499`. Старые index-каталоги без reviewed не перезаписывались; final evidence относится к reviewed outputs.

Go executor экспортировал **synthetic** canonical whole-block repeat:2 attempts/6 metadata-only runs. Windows и Linux race outputs независимо проверены Python, включая explicit cross-OS mapping и incomplete frozen-plan negative. Linux raw tmp/t15-canonical-batch-race-20261018, index tmp/t15-batch-index-canonical-reviewed-20261018. Frozen plan SHA `6b90b964b049006be844bde4425e9c631d5f1f1248c5044814478c71aa49bd20`. Canonical binding PASS, provenance UNKNOWN, run_quality FAIL из-за отсутствия клиентских/raw измерений. Это contract fixture, не исследование алгоритмов.

## Проверки и продолжение

Windows go test/vet/build PASS; Linux `go test -race ./... -count=1` PASS; Python173 tests PASS; workflow YAML parse PASS. Hosted workflow дополнен Go/Python canonical export и general batch audit normal/interrupt/CLI/SIGINT fixtures. Предыдущий2986655/CI39142760379 all3SUCCESS; новый CI проверяется после push.

Fresh read-only review обнаружил P2 preservation gap: nested receipt failure и поздняя ledger error. Исправлен RED→GREEN и общим suite; malformed receipt/missing claimed payload/неверный SHA сохраняют другие runs. Также проверены order/IDs/path/limits/config/counts, orphan directories, два invalid, canceled cooldown/pre-dispatch, missing fatal receipt, event cap, source mutation, no-overwrite и rehashed malformed index metadata.

Resolved output path проверяется до audit/staging: directory alias не может писать index внутрь raw. Regression RED→GREEN; на Windows без symlink privilege используется synthetic resolved-alias seam, реальный symlink проверяет hosted Linux suite.

Далее: fresh batch audit/job join в canonical projector без доверия к cached index; plan/registration provenance и оставшиеся T14/T15 acceptance. Затем T16/T17 calibration/precision/pilot и аналитика. Main study не запускалась и требует отдельного бюджета.
