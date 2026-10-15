# ADR0033 — canonical manifest/seal и explicit unsealed output

15.10.2026. Scoped senior-architect plan, продолжение ADR0023/0032. Модули: scripts.canonical_manifest (projection, bounded no-overwrite publication, storage verification), existing verify_run/source binder/retention helpers, focused tests. Routing API1/protocol2 и raw schemas не меняются.

## Manifest materialization

Источник — повторный verify_run с optional полным source evidence triplet, bounded inventory и raw documents. Caller не может передать готовый trusted verification report через CLI или вручную задать commit, block, machine fields, статус valid. Canonical projection собирает только фактически известные config/run/source/settings/environment/clock поля. Job series/block берутся из validated job resolution; standalone functional receipt без identity не превращается в block1. Commit/dirty определяются verified committed source chain, не текущим HEAD. Mandatory unknown fields перечисляются с reasons, canonical schema не ослабляется.

Manifest phases — planned producer-scenario offsets из verified resolution/load plan, не измеренные wall-clock boundaries; actual clock/timeline evidence хранится в payload. Unknown clock resolution/error/evidence и fault absolute uncertainty остаются null. Network mode описывается как owned-compose-networks с проверенными service/network bindings, без предположения о driver bridge. Engine и runner domains сохраняются в raw отдельно. Canonical environment использует engine domain; CPU model допустим из согласованных app observations того же engine. Unknown virtualization не подменяется словом «Docker».

Projection может быть ready лишь при schema1 validation, всех обязательных реализованных run gates pass, source_verified committed chain и job identity. Иначе blocked. Main/preregistration/scientific acceptance не доказываются storage integrity; CLI не присваивает H1/H2 eligibility или research_results. Future calibration/protocol gates должны войти в verifier до main, не обходиться seal tool.

## Immutable envelope

Отдельный fresh output вне source. Всегда verification.json, projection.json, seal-state.json и checksums.sha256. При blocked status=unsealed, manifest.json и payload отсутствуют: это диагностический результат, не canonical valid manifest и не retention raw.

При ready копировать полный bounded raw tree в payload/ через existing source_file/copy_exact, без изменения original. Manifest artifact_sha256 содержит все payload/<relative path>, включая raw receipt; не содержит manifest/checksum/metadata самого envelope. Окончательный checksums.sha256 дополнительно покрывает manifest.json, verification/projection/seal-state и payload, но не себя. После copy до publication снова сверить source inventory; при mutation/IO/unsafe paths отказ. Shared helpers: inventory/hash/path bounds/secret scan, atomic no-replace publish_directory и fsync; не создавать второй архиватор. Каждый metadata document≤8MiB. Default file/byte limits соответствуют retention; all paths regular/no reparse/case aliases.

Staging private в parent destination, files0600, directory0700; публикация атомарная без overwrite. Existing destination, включая empty dir/symlink, не заменяется. Cleanup только собственного tempfile. Старые envelopes append-only; новый evidence version получает новый output path.

`verify` проверяет exact envelope member set, bytes/checksums, canonical manifest↔payload inventory и metadata projection. Scope storage_integrity_only: это не переоценка scientific/source/runtime условий стороннего forged bundle и не криптографическая аутентификация. Повторная научно-техническая проверка выполняется existing verify_run на payload с исходными source evidence roots и закреплённым verifier commit.

## Проверки

Known blocked functional/source/machine/precision facts не становятся valid; actual normal/interrupt дают конкретный unsealed output. Synthetic positive materialization проверяет format/copy/hash/publication semantics и явно не является scientific evidence. Negatives: missing/foreign identity, false positive gates, self hash/unsafe paths, overwritten output, metadata/payload corruption, forged extra members, reparse, bounds и source mutation. Full Python suite, focused relevant Go checks только если меняется Go (сейчас не требуется); fresh whole-boundary review. Status/Issue15/Project In Progress; canonical identity для batch/native и per-attempt index остаются следующей полной приёмкой, T15 не закрывать по unsealed report.
