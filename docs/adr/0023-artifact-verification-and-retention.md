# ADR0023 — T15 verifier, provenance и immutable retention

13.10.2026. Scoped senior-architect plan. Protocol2/public routing API1 неизменны; первичные scientific gates не ослабляются.

## Контекст и границы

T14 сохраняет owned run/batch receipts, raw/parsed streams, frozen config и hashes. Existing functional auditors подтверждают конкретные fixtures, не general seal. Старые runs имеют source_verified=false; canonical manifest schema1 требует commit/dirty/environment/clock evidence, поэтому нельзя записать текущий checkout commit как будто он идентифицирует старый Docker image. Unknown physical tail остаётся null, active-kill/O08 и H1/H2 precision не inferred из checksum или ns representation.

T15 реализуется последовательно, но приёмка включает весь список ниже. Ни archive round-trip, ни integrity-only inventory не завершают задачу.

## Модули и data contracts

1. `scripts/artifact_retention.py`: bounded complete file-tree inventory/hash, archive/restore и внешний checksum index. Это offline Python tool на stdlib; не второй Go coordinator. Retention envelope `retention-manifest.json` schema1/protocol2/kind retained_artifact_inventory, research_results=false; file paths/sizes/SHA256 и identity исходного receipt. Payload лежит отдельно под payload/. Inventory не называется canonical manifest.json и не присваивает valid статус.
2. `scripts/verify_run.py` (следующий шаг): general schema/raw/config/identity/sequence reconciliation; отдельные integrity/execution/physical/source/runtime/precision gates, reasons и unknown quantities. Поддерживает completed/invalid/interrupted с сохранением raw; partial не научно valid. Existing replica_observation переиспользовать; physical unique attempts и client/router set differences не скрывать агрегатами.
3. Provenance capture: closed source snapshot, actual compiler/image mapping, runtime/host observations и clock calibration references. Для старого образа unknown остаётся unknown; source proof требует нового build, не заднего заполнения current commit. Resource request/env не evidence enforcement.
4. Canonical manifest/checksum seal: только из проверенных evidence; payload hashes в manifest, checksum list дополнительно включает окончательный manifest, сам checksum не хешируется в manifest. После seal version append-only. Scientific validity проверяется отдельно от storage integrity.
5. Batch verifier/exclusions/index: reconcile canonical schedule, all attempts/partial rows, independent blocks и frozen exclusions; unknown/IO/cancel/unsafe cleanup fatal, не external invalid. Immutable per-attempt index не выбирает успешные методы разных attempts. Интеграция с T14 callback/CLI после реализации verifier.

## Retention state и safety

Read source → complete bounded inventory/receipt-hash check → stream-copy into private staging envelope → повторная проверка source inventory (mutation invalid) → retention index/checksums → archive → verify → atomic no-overwrite publication. Restore читает/проверяет весь inventory/member set до публикации в fresh output. Файлы/paths/bytes/count bounded; archive path traversal, duplicate/case aliases, symlinks/reparse/special files и undeclared members rejected. No overwrite/merge/prune. Temporary cleanup только собственный checked temporary resource; source/raw не изменяются. Hardlink atomic publication на том же parent volume; unsupported operation — явный отказ, не fallback overwrite.

Retention checksum manifest относится к storage envelope, не recursive научному manifest. Future canonical manifest может быть payload file и подчиняется собственной checksum semantics. SHA256 доказывает byte consistency относительно trusted inventory, не авторство. Data authenticity/source/runtime gates остаются отдельными.

Credential scan до публикации: запрещённые secret filenames и известные credential/key/env patterns, без вывода найденных значений. Lease token_id, hashes/image digests не считаются credentials автоматически. Непредвиденный match — отказ с path/reason; не silent removal. Private repository/raw storage сохраняются. Retention сама не выдаёт сторонний доступ и не отправляет raw в GitHub.

### Ограничения реализованного storage envelope

Default: 10000 файлов/директорий, суммарно 1GiB payload; явные limits допускают максимум100000 файлов/1TiB. Каждый копируемый файл ограничен исходным inventory size: короткий/растущий поток приводит к отказу, лишний байт не записывается. Restore использует тот же bounded copy. Receipt SHA256 — только64 lowercase hex и существующий payload path; null не является hash. Secret extensions и .env проверяются через casefold.

До ZipFile выполняется EOCD/ZIP64 preflight и проход central directory без создания ZipInfo: размер directory≤8MiB, actual count совпадает с declared и≤max_files+2. Весь archive≤payload budget+32MiB; каждый read≤8MiB и только внутри зафиксированного file extent. Два metadata files каждый≤8MiB. `_EndRecData`/central constants — локализованная зависимость от stdlib, проверенная по установленным CPython3.12.1 и3.10.12; перед обновлением toolchain обязательны round-trip/forged-directory negative tests. Ограничение metadata может отклонить набор с очень длинными именами даже при допустимом file count — явный отказ, не частичный архив.

No-replace publication: Windows os.rename и Linux renameat2(RENAME_NOREPLACE) для целого restored tree; unsupported platform/filesystem — отказ. Семантика проверена по [Python os.rename](https://docs.python.org/3.12/library/os.html#os.rename) и [Linux rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html). Archive публикуется hardlink внутри одного parent volume. Эти гарантии предотвращают перезапись чужого destination; checksum не доказывает отсутствие всех возможных секретов или malicious authorship.

## Validation/checklist

### Observed run verifier: первая граница реализации

Уточнение19.10: envelope сохраняет files/bytes, пустые директории не входят в inventory. Fresh batch verifier поэтому трактует отсутствующий runs/ как empty retained set и затем проверяет каждую ledger slot обычным способом. Это позволяет восстановить canceled-before-dispatch batch без фиктивного materialized run. Missing payload выполненной observed slot по-прежнему FAIL; receipt/ledger не переписываются и архивный формат не меняется. RED→GREEN regression и [actual restore audits](../development/t15-retention-verification.md) проверяют обе стороны условия.

`scripts/verify_run.py` читает закрытый owned Compose receipt v1 и complete inventory. Report schema1/protocol2/kind observed_run_verification; каждая gate имеет status pass/fail/unknown и bounded reason codes. Source/runtime/precision/measurement completion пока unknown: никакого valid scientific manifest. Новый report не изменяет исходный receipt и raw. Native/batch/canonical-seal интеграция остаётся следующим шагом, неподдерживаемый receipt явно fail.

Inventory до/после чтения должен совпадать. Каждый открытый document/stream проверяется против inventory hash; JSONL≤1MiB на строку, aggregate record limit default200000/max10000000, files/bytes как retention. Limits включают parsed и original k6 rows; превышение — fail, без silent truncation. Event index использует bounded in-memory maps, а не обещание constant memory для произвольной серии.

Проверяются exact Go ResolveLoad projection (warmup/hold/ramp/zero stages), config/resolution/load/phase/seed/VU binding, raw k6↔parsed client/summary, floor(planned area)/actual terminals/drops/gap; timeline покрывает каждый initial state и measurement target. Raw parser сохраняет producer_stream anchor→events→summary semantics, отвергает fatal/panic/unknown ARR_ и observations после summary; partial без summary остаётся unknown. Work identity/class пересчитывается по закреплённому mix64(seed+mix64(index)); client/physical class совпадает. Identity/duplicate logical terminal/reservation/physical attempt, successful client↔router↔replica relation, sample trace reason/winner n_before/score/age_changes_winner и health identity обязательны. Между clock domains duration/offset напрямую не сравниваются. Cohort определяется временем client send в [start,end), drain completions сохраняются. JSON nesting≤128; parse recursion не выходит из structured fail report. Report сохраняет input inventory SHA256/count/bytes; execution pass пока относится к closed receipt, не новым independently collected runtime evidence.

Client/router set differences выводятся counts и deterministic sample≤32; полные множества восстанавливаются из raw. Transport-before-router/response-loss не подменяются физическими событиями: unmatched не скрывается и reconciliation unknown до отдельного объяснения. Known missing success/duplicate attempt — fail. Physical gate переиспользует boot sequence audit: definite loss — fail, unclosed boot без доказанной потери — unknown/null tail. `physical=pass` здесь относится к проверенным mixed stdout, не всем source/runtime/scientific условиям.

CLI stdout содержит report, exit1 при fail gate, exit0 — отсутствие выявленного fail в реализованных проверках; unknown научные prerequisites остаются explicit. Нельзя трактовать exit0 как eligibility или основание confirmatory run. Missing/invalid metadata и partial execution сохраняют причины; source/files не исправляются ради прохождения.

- Integrity layer: valid tree, corruption/missing/extra/duplicate files, source mutation/unsafe paths/symlink, bounded bytes/files и secret refusal. Synthetic fixtures только для semantics.
- Archive: actual closed normal/aborted owned data round-trip, identical inventory/bytes, no source writes; malicious ZIP traversal/duplicate/case/bomb/undeclared member; existing destination untouched; partial failure не публикуется как ready.
- General run verifier: raw↔parsed equality, phases/config/seed/order/registration, no duplicate attempt, loss/unknown tail не превращается в zero; known-good/bad trace fixtures и actual source comparison.
- Source/runtime/precision: new clean-build evidence и independent runtime captures, clocks по ADR0002/0013; no false H1/H2/valid labels. Manifest schema/negative claims tests.
- Batch/index/restore: every attempt retained, coverage/error log/checksum index; verifier integration/fresh review/race/CI/Issue/Project. T14/T15 остаются IP до полной приёмки.
