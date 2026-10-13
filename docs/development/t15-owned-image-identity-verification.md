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
