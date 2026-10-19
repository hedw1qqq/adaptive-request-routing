# T15 — план независимой проверки происхождения плана

18.10.2026. Scoped senior-architect plan после ADR0035. Public routing/HTTP API1 и protocol2 не меняются.

## Граница и порядок

1. Сначала independently revalidate referenced E09 selection/pilot raw из explicit evidence directory. Captured selection metadata уже проверена; её наличие не доказывает целостность referenced files. Проверять portable local paths, duplicate/alias, regular files, bounded streaming SHA, unchanged stats и exact selection bytes. Не выполнять содержимое файлов. Gate называется integrity, не качество калибровки или научная обоснованность выбранных rates. На этом шаге compiler plan_provenance остаётся UNKNOWN.
2. Затем source-bound replay через существующий cmd/experiment, собранный из committed snapshot pinned compiler. Reuse prepare_snapshot/verify_committed_source и runner build proof; не вводить второй planner. Проверить полный plan, выбранный batch schedule и каждый distinct assigned job resolution. Для registered replay материализовать exact captured registration/selection и только уже проверенные referenced files. Сравнивать typed JSON values, exact template/registration hashes сохранять без Python reserialization.
3. Добавить explicit compiler-evidence options к fresh batch/canonical audit. Cached report не становится trusted proof; source identity и inputs inventory включаются в наблюдение. До и после replay, и после staging перед publication, проверять sources. Без доказательств — unknown; contradiction — fail. Runtime/source/precision/selection validity остаются отдельными gates.

## Первый bounded шаг

Реализован18.10: [код/команды/evidence](../development/t15-registration-reference-verification.md). Следующая реализация — пункт2 source-bound replay, затем integration compiler-evidence из пункта3.

Уточнение пункта2: сначала pure bulk compiler API/CLI `reproduce-batch`, затем source-bound Python bridge. Одна команда переиспользует BuildPlan/NewPreparedBatch/Resolve, проверяет exact captured plan и schedule, выдаёт resolutions всех запрошенных assigned identities без исполнения workloads. Это избегает повторного hashing больших pilot refs на каждый subprocess. LoadRegistrationWithEvidence сохраняет прежнюю валидацию, но позволяет explicit evidence directory отдельно от immutable captured registration file; LoadRegistration(path) сохраняет старую relative-base семантику. Pure replay output source_verified=false: лишь следующий bridge, проверяющий committed source/locked compiler/recompiled executable и все joins, сможет подтвердить compiler provenance. До integration plan_provenance остаётся UNKNOWN.

Pure bulk step реализован19.10 по [ADR0036](../adr/0036-bulk-compiler-replay.md), [evidence](../development/t15-bulk-compiler-verification.md). В последующем milestone того же дня source-bound bridge и integration реализованы по [ADR0037](../adr/0037-source-bound-compiler-audit.md), [actual evidence](../development/t15-source-compiler-verification.md). Ни pure-команду, ни bridge повторно писать не требуется; scope и review ruling приведены ниже.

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

## Scoped bridge contract (19.10)

Новый scripts/compiler_provenance.py переиспользует verify_committed_source/verify_payloads/runner buildinfo, sanitized compiler_environment и locked native SDK. Проверяет built+runner proof headers/payloads/Git/source/lock/compiler hash/host, затем **собирает новый временный native executable** из проверенного source с теми же -trimpath/-buildvcs=false/CGO0 и требует exact SHA исходного runner proof до исполнения. Captured runner напрямую не исполняется. Не создавать второй planner.

Fresh private capture получает report только из текущего verify_batch, копирует exact metadata в новый compiler-output вне raw/proofs/evidence, создаёт requests из всех audited assignments, вызывает pure reproduce-batch один раз и сравнивает full plan/schedule/every resolution с raw join. Budget и zero-dispatch поддерживаются. Registered nondefault требует independent registration_reference_integrity PASS. Caller-selected root/commit не заменять HEAD. Привязка compiler commit к runtime source — отдельный gate: mismatch FAIL, missing run source UNKNOWN.

Optional compiler_evidence={repo,build_root,runner_root,output,go?} в batch/canonical audit; CLI --compiler-build-root/--compiler-runner-root/--compiler-output all-or-none, --compiler-repo и --compiler-go optional. Evidence output создаётся fresh и содержит intent, compiler query/build/replay outputs, exact input copies/native executable и nonrecursive hash map в compiler-replay-provenance.json. Defaults без новых subprocess/IO совместимы. Новые gates compiler_reproduction и compiler_run_source_alignment; plan_provenance PASS только при successful replay и registered metadata/reference agreement. Pilot validity/precision/runtime/quality не повышаются.

Все subprocess bounded (build≤300s, replay≤60s, stdout≤64MiB/stderr≤8MiB), aggregate capture≤256MiB; raw/reference bounds прежние и отдельны. Выход diagnostics при missing evidence UNKNOWN, contradictions/IO/byte/command/rebuild mismatch FAIL. Sources, compiler/proof hashes, raw/reference inventories и capture outputs сверяются после replay и late после staging перед publication. Cached JSON не является самостоятельным trusted proof. Рабочая модель — завершённые immutable files и trusted OS/SDK, не hostile writer/SDK replacement с подделкой всех наблюдений.

Validation: mocked subprocess controls/rehashed source/binary/proof/response/request mismatch, no execute before proof+rebuild; actual committed bdc91df source, default/pilot/zero-dispatch positive, corrupted isolated evidence copy negative, source guards/tamper/no-overwrite, full appropriate suite и fresh boundary review. CI использует уже созданные committed build/runner proofs, не запускает main workloads. T15 остаётся открытой до остальной приёмки.

Review ruling19.10: confirmed P2 — nondefault registration_inputs legacy UNKNOWN смешивал scientific pilot validity с provenance. Actual source replay воспроизвёл дефект: default PASS, pilot UNKNOWN при compiler/reference PASS. Plan provenance теперь требует successful compiler replay, registered kind, prepared_inputs PASS (exact registration metadata) и independent references PASS. Legacy registration_inputs для pilot остаётся UNKNOWN: качество выбора rates не доказано. Late reference failure также понижает compiler/plan gates, сохраняя историческое capture и все run reports. Scientific flags не повышаются. Цена ошибочного разделения — неверно трактовать provenance как разрешение main; отдельные science/runtime/precision blockers и acceptance прямо запрещают это.
