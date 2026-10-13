# ADR0025 — actual image binaries и compiler metadata

13.10.2026. Scoped senior-architect continuation T15/ADR0024. Protocol2/API1/formulas неизменны.

## Решение и contract

`scripts/image_binary_provenance.py` выполняет read-only image inspect/save по exact ID и explicit context; не создаёт и не запускает контейнер. Fresh output содержит original image.tar, inspections, selected manifest/config identity, final router/replica/clock-relay bytes и raw `go version -m -json` output. Метаданные читаются из ELF, бинарники не исполняются. Compiler verified только при matching observed GoVersion/GOOS/GOARCH/CGO/trimpath/module path всех трёх файлов; requested version отдельно.

Docker Engine может идентифицировать image как config digest либо OCI index/manifest digest. Обе формы проверяются по actual export и inspect; нельзя всегда считать image ID hash(config). OCI graph ограничен выбранным linux/amd64 runtime. Nested index≤4, descriptors/hash/size проверяются, config rootfs diff_ids совпадают с inspection. Legacy manifest.json поддерживается только при config digest==image ID и exact ordered diff_ids. Config/labels связываются с source build evidence отдельно до run source gate; metadata capture само по себе не scientific manifest.

CI38420728743/fdefe14 выявил несовпадение inspected image ID с OCI root descriptor. Config-identity OCI export допускается только при одном export root и exact selected config digest==inspected image ID; ambiguous roots/произвольный другой ID rejected. Synthetic воспроизведение RED→GREEN не заменяет дальнейшую hosted проверку формата и failure diagnostics.

Layers рассматриваются по порядку base→top. Compressed blob digest и uncompressed tar DiffID различны; оба проверяются. Поддерживаются tar/gzip, другие encoding — explicit unsupported. Для трёх root paths применяются overwrites/explicit whiteouts/root opaque whiteout; whiteout влияет на нижние слои, не на additions того же слоя. Target symlink/hardlink/special file и duplicate canonical paths rejected. Остальной rootfs не извлекается на host; bounded parsing не исполняет содержимое image. Не называть это general container runtime или полной attestation verification; non-runtime attestation branches вне проверяемого graph.

Report schema1/protocol2/kind image_binary_provenance, image/platform/daemon/config/manifest IDs, archive SHA, per-binary SHA/bytes/buildinfo и payload hashes. compiler_verified=true относится только к подтверждённым binary metadata. source/run/runtime/resource/precision/H1/H2 flags остаются false/unknown до соответствующих capture/bindings. Старый build-provenance.json не правится; новый append-only документ ссылается на его hash.

## Limits, risks и validation

Archive≤72MiB, uncompressed layers aggregate≤64MiB, layer count≤128, tar headers aggregate≤20000, JSON≤2MiB/nesting128, target binary≤16MiB. Buffers bounded; compressed bomb, bogus tar size/PAX, unsafe/duplicate paths, missing targets, mismatched digest/size/DiffID/platform/metadata — отказ. Publication atomic no-replace по ADR0024; raw retained on failure. No registry access/upload/prune/container lifecycle mutations. Inspection/daemon до и после capture совпадают.

Layers читаются последовательно: references не материализуются целиком до проверки aggregate expansion budget. Shapes JSON index/manifest/config/inspection проверяются до field access; некорректный config object даёт controlled contract failure. Fresh review обнаружил pre-budget layer materialization (P1) и unchecked config shape (P2); оба воспроизведены негативными tests и исправлены RED→GREEN.

Tests: legacy/OCI/nested index, compressed layers/whiteout order/overwrites, corrupt/missing/wrong-platform/digest/size/bounds/target symlink; compiler mismatch/duplicate settings/path; existing output preserved. Actual existing committed image export и ELF metadata с независимой validation. Fresh review/focused/full/hosted CI и evidence; T15 не закрывать до run binding/runtime/canonical manifest/batch.

Primary sources проверены13.10.2026: OCI image-specv1.1.1 [manifest](https://github.com/opencontainers/image-spec/blob/v1.1.1/manifest.md), [index](https://github.com/opencontainers/image-spec/blob/v1.1.1/image-index.md), [layer](https://github.com/opencontainers/image-spec/blob/v1.1.1/layer.md). Actual Docker28.3.2 export подтвердил nested index image ID и selected runtime config отдельно. Локальный Go1.27.2 CLI подтвердил JSON buildinfo decoding Linux ELF на Windows; версия actual binaries устанавливается последующим capture, не этим наблюдением.
