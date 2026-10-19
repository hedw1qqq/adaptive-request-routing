# T15 — план независимой проверки происхождения плана

18.10.2026. Scoped senior-architect plan после ADR0035. Public routing/HTTP API1 и protocol2 не меняются.

## Граница и порядок

1. Сначала independently revalidate referenced E09 selection/pilot raw из explicit evidence directory. Captured selection metadata уже проверена; её наличие не доказывает целостность referenced files. Проверять portable local paths, duplicate/alias, regular files, bounded streaming SHA, unchanged stats и exact selection bytes. Не выполнять содержимое файлов. Gate называется integrity, не качество калибровки или научная обоснованность выбранных rates. На этом шаге compiler plan_provenance остаётся UNKNOWN.
2. Затем source-bound replay через существующий cmd/experiment, собранный из committed snapshot pinned compiler. Reuse prepare_snapshot/verify_committed_source и runner build proof; не вводить второй planner. Проверить полный plan, выбранный batch schedule и каждый distinct assigned job resolution. Для registered replay материализовать exact captured registration/selection и только уже проверенные referenced files. Сравнивать typed JSON values, exact template/registration hashes сохранять без Python reserialization.
3. Добавить explicit compiler-evidence options к fresh batch/canonical audit. Cached report не становится trusted proof; source identity и inputs inventory включаются в наблюдение. До и после replay, и после staging перед publication, проверять sources. Без доказательств — unknown; contradiction — fail. Runtime/source/precision/selection validity остаются отдельными gates.

## Первый bounded шаг

Реализован18.10: [код/команды/evidence](../development/t15-registration-reference-verification.md). Следующая реализация — пункт2 source-bound replay, затем integration compiler-evidence из пункта3.

Уточнение пункта2: сначала pure bulk compiler API/CLI `reproduce-batch`, затем source-bound Python bridge. Одна команда переиспользует BuildPlan/NewPreparedBatch/Resolve, проверяет exact captured plan и schedule, выдаёт resolutions всех запрошенных assigned identities без исполнения workloads. Это избегает повторного hashing больших pilot refs на каждый subprocess. LoadRegistrationWithEvidence сохраняет прежнюю валидацию, но позволяет explicit evidence directory отдельно от immutable captured registration file; LoadRegistration(path) сохраняет старую relative-base семантику. Pure replay output source_verified=false: лишь следующий bridge, проверяющий committed source/locked compiler/recompiled executable и все joins, сможет подтвердить compiler provenance. До integration plan_provenance остаётся UNKNOWN.

Pure bulk step реализован19.10 по [ADR0036](../adr/0036-bulk-compiler-replay.md), [evidence](../development/t15-bulk-compiler-verification.md). Source-bound bridge и integration ещё не выполнены; следующий executor начинает с них, не переписывает готовую pure-команду.

Модули: новый scripts/registration_evidence.py; prepared_inputs capture остаётся immutable. Optional registration_evidence_root в verify_batch/seal_batch_run и CLI; existing defaults без новых IO совместимы. Отдельный registration_reference_integrity gate сохраняет отличие от registration metadata agreement. Наблюдение содержит относительные paths/hashes/bytes и canonical inventory SHA, без абсолютных external paths. Publication поздно перепроверяет именно те refs, которые дали PASS. Missing files — unknown с причиной, SHA/path/budget contradiction — fail. Наличие root при отсутствующей registration capture — fail, нельзя silently проигнорировать.

Defaults external evidence: ≤10000 declared files/≤1GiB aggregate, общие override maxima retention не расширять. Parent directories и leaf без symlink/reparse; aliases/casefold duplicates запрещены, traversal/absolute/colon/backslash rejected до IO. Selection reference и inputs scoped относительно registration directory, как Go LoadRegistration. Root не должен находиться в output/staging. Raw source не меняется; large pilot files не копируются в Git или canonical envelope автоматически. Explicit внешнее evidence должно храниться с raw по T15 retention procedure.

## Риски и проверка

- Не называть hash PASS scientific provenance: новый gate отдельно от compiler, calibration/selection validity/precision.
- Safe paths и root containment: traversal/aliases/symlink/nonregular/duplicate, oversized/short file, mismatch selection/raw, mutation during stream и late publication negatives.
- Missing historical files: unknown с конкретным reason, остальные batch runs/reports сохраняются.
- Positive fixtures synthetic, including externally checked refs. Actual pilot evidence пока нет; не создавать фиктивные результаты. Cross-language Go selection fixture нужен для relative-base agreement.
- Первый шаг — tests RED→GREEN, focused/full Python, source late guards, docs/status/Issue/CI; compiler replay отдельным следующим milestone. Fresh boundary review перед commit, без параллельных implementers.

## Открытые prerequisites

Качество pilot, фактическая calibration и main freeze не выводятся из referenced SHA. Source replay нужно привязать к explicit committed source proof, не текущему HEAD или произвольному executable path. Не выполнять сохранённый binary до проверки proof/host compatibility. Ограничить общую длительность и stdout/stderr replay, сохранять failure evidence. Full goal и T15 остаются открыты до всей приёмки.
