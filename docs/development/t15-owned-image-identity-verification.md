# T15 — retained owned execution identity

13.10.2026. Step1 [ADR0026](../adr/0026-owned-run-image-binding.md); public API и экспериментальная семантика неизменны.

`ComposeOwner.VerifySettings` сохраняет actual image_id после двух согласованных inspections. Первый подтверждает owner/expected image; второй проверяет settings и app entrypoint/command against generated spec. Root/binary-overriding mounts любого типа запрещены для app. Snapshot не сохраняет full Env/token; inherited auxiliary command/entrypoint не включаются. Старые snapshots не дополняются задним числом.

## Evidence

Actual fixture `tmp/t15-owned-image-identity-20261013`: TestComposeOwnerLive PASS114.61s, создано9services/3networks,8started, generator fresh, owned cleanup verified. Использован existing committed app image `sha256:8a171ccdcd0b260fda4a30a9ce61f04287a6545ef93dea8fa30596347847130e`; fixture не доказывает, что latest Go owner или generator scripts происходят из того же commit.

Независимые проверки сравнили9full image IDs,6app execution arrays с compose.json, container IDs с created ownership row, отсутствие Env/auxiliary arrays; cleanup audit сверил daemon ID и отсутствие owned ресурсов. Source/resource/H1/H2 flags false.

```powershell
$env:ARR_COMPOSE_APP_IMAGE='sha256:8a171ccdcd0b260fda4a30a9ce61f04287a6545ef93dea8fa30596347847130e'
$env:ARR_COMPOSE_OWNER_FIXTURE_DIR=(Join-Path (Get-Location) 'tmp/NEW-owned-identity')
go test ./internal/experiment -run ComposeOwnerLive -count=1 -v
.venv/Scripts/python.exe -m tests.compose_owner_check --input tmp/NEW-owned-identity --verify-daemon
go test ./internal/experiment -run ComposeSettings -count=1
```

Негативные entrypoint/command/binary volume/root tmpfs tests сначала воспроизвели acceptance ошибку, затем GREEN. Fake-backed bridge проверяет retained image/arrays/container ID и second-inspection image mismatch. Focused Linux race PASS; fresh whole-boundary read-only review без concrete P1/P2. Full Windows Go tests/vet/build и внешний consumer PASS; Linux full Go race и внешний consumer race PASS. Hosted CI отдельно.

Осталось выполнить ADR0026 steps2–4: immutable committed generator inputs, offline full dependency binding, runtime/host capture/canonical manifest. Image ID сам по себе не подтверждает source всего run, byte integrity generator bind или научную пригодность.

## Functional run из одного committed snapshot

Actual root `tmp/t15-current-provenance-wx0i2jd2`, source commit `c3b40fe5b017b666196c9b421b3be31bd50429b2`. Новый build image `sha256:bb94c3d4fd522400daedcae23d247e08bf64e3adec394feef63cd72b29e91d8b`, selected config `sha256:682e375c7b3b10d8c6c6ca700f05c5632b33f48fbb84f4cab44b3e604109608a`. Build8/binary10payload hashes независимо совпали. Три image ELF и runner, скомпилированный из snapshot, имеют observed Go1.27.2; runner metadata отдельно сохранены в runner.buildinfo.json.

CLI run `functional_c3b40fe_source` использовал `--source-root` того же `build/source`; generator bind указывал на committed load scripts. Full source inventory до/после run совпал с source_inventory_sha256. Immutable after-observation и general verifier report сохранены вне run payload. Load SHA256: core.mjs `a31b1d3696e8d1243a63522eabd763009fda248eb3792fb240bec9d1d10a7e6e`, workload.mjs `8724fffe8f2d68199d3c0820b6df2544ce3fed324fa42a2e93a3285f0261275b`.

CLI exit0/completed; planned390/actual390/dropped0/gap0. Independent compose_run_check подтверждает37payload hashes, raw/identity/timeline и actual daemon cleanup. Дополнительное сравнение6app settings проверило exact new image/entrypoint/command/container IDs. General observed verifier: integrity/execution/configuration/events/generator/timeline/physical/clock_binding pass; source/runtime/precision/measurement_completion unknown. Это реальное функциональное evidence для следующих binder tests, а не заранее реализованный general source gate. Нет H1/H2 claims.

CI38422151694/c3b40fe: committed build+binary capture step SUCCESS, Go/schemas jobs SUCCESS; container-functional был in_progress при проверке этого milestone. Compatibility config-ID correction подтверждена actual hosted step; полный CI outcome проверяется отдельно.
