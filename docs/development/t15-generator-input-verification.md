# T15 — owned generator inputs

13.10.2026. [ADR0026 step2](../adr/0026-owned-run-image-binding.md). До Create RunCompose сохраняет core.mjs/workload.mjs в private payload и readable input/load copies, затем generator получает read-only owned bind. Input source mutation после capture не меняет consumed copies. После cleanup проверяются private/readable bytes относительно исходных SHA/size; mismatch/IO остаётся ErrRunArtifacts/fatal.

Source files regular/nonempty/stable identity/size/mtime, каждый≤1MiB. Private scripts входят в payload budget, readable copies дополнительно bounded2MiB; это не filesystem quota для всех input/staging. Source paths и Env не сохраняются в metadata. Current pair имеет только локальный import workload→core; новый dependency требует explicit contract update.

## Actual fixture

`tmp/t15-generator-snapshot-normal-20261013`: TestRunComposeLive PASS154.02s, app image `sha256:bb94c3d4fd522400daedcae23d247e08bf64e3adec394feef63cd72b29e91d8b` отc3b40fe; Go coordinator snapshot revision ещё была незакоммиченной, поэтому full source gate не заявлен. Functional run completed390planned/390actual/dropped0/gap0. Independent compose_run_check подтвердил41payload hashes, raw/config/timeline/owned identity и actual daemon cleanup.

| Script | Bytes | SHA256 |
|---|---:|---|
| core.mjs | 13047 | `a31b1d3696e8d1243a63522eabd763009fda248eb3792fb240bec9d1d10a7e6e` |
| workload.mjs | 2978 | `8724fffe8f2d68199d3c0820b6df2544ce3fed324fa42a2e93a3285f0261275b` |

Before/after metadata, private scripts и actual readable copies совпали. Report сохранён вне raw: `tmp/t15-generator-snapshot-normal-20261013.observed.json`. Observed integrity/execution/configuration/events/generator/timeline/physical/clock_binding/generator_input pass; source/runtime/precision/completion unknown, scientific flags false. SHA equality — consistency, не scientific result/attestation.

## Повторение

С existing pinned app image и fresh output:

```powershell
$env:ARR_COMPOSE_APP_IMAGE='sha256:bb94c3d4fd522400daedcae23d247e08bf64e3adec394feef63cd72b29e91d8b'
$env:ARR_COMPOSE_RUN_FIXTURE_DIR=(Join-Path (Get-Location) 'tmp/NEW-generator-snapshot-run')
go test ./internal/experiment -run '^TestRunComposeLive$' -count=1 -v
.venv/Scripts/python.exe -m tests.compose_run_check --input tmp/NEW-generator-snapshot-run --verify-daemon
.venv/Scripts/python.exe -m scripts.verify_run --input tmp/NEW-generator-snapshot-run
```

Не overwriting existing raw. Actual bytes доступны в private local tmp, в Git только docs/tests/code. Для нового host сначала build pinned image; exact current source binding пока отдельная следующая задача.

## Review и checks

Fresh Go review P2: negative tests ошибались на missing input directory до script validation. Setup исправлен; временное удаление size validation теперь воспроизводит FAIL empty/oversized cases, восстановление — GREEN. Source mutation после capture сохраняет copies; input corruption rejected; symlink rejected (Windows skip только если host не разрешает создание); POSIX copies0644/private0600.

Fresh Python boundary review P2: только4root capture files распознавались как new contract. Readable copy-only и owned mount-only без metadata ошибочно оставались legacy unknown. Оба probes RED→GREEN; полный capture independently audited. Malformed mount shapes возвращают failed gate; completed CI oracle не скрывает generator_input fail. Genuine old run без copies/owned mount остаётся unknown. Изменения не делают source verified.

Focused26/full101Python tests PASS; Windows full Go tests/vet/build и Linux full Go race/external consumer race PASS на этой границе. Дополнительный Linux umask077 focused race подтвердил readable/private permissions и symlink checks. Hosted CI нового milestone проверяется после commit. T15 остаётся IP: полного source binder, runner provenance, runtime/host/canonical manifest и native/batch/index ещё нет.
