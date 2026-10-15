# T15 — canonical manifest materializer и unsealed evidence

15.10.2026. [ADR0033](../adr/0033-canonical-manifest-seal.md) реализован в scripts.canonical_manifest. Это следующий слой T15 после runtime/resources verifier. Native/batch identity и immutable per-attempt index ещё обязательны; задача In Progress.

## Поведение

`seal` повторно выполняет existing verify_run и optional полный source binder. Canonical projection содержит только известные facts; неизвестные commit/dirty/block/series/machine/precision не получают defaults. Все обязательные gates проверяются; одного значения pass в report недостаточно для заполнения отсутствующих facts. Source commit берётся из доказанной build/image/generator/runner цепочки, не текущего HEAD. Job identity пока доступна только при valid job-resolution в raw; standalone functional raw честно остаётся без series/block.

Blocked projection публикует fresh private envelope из verification.json, projection.json, seal-state.json и checksums.sha256. Статус unsealed, без manifest.json/payload; CLI exit1 ожидаем и не означает, что потерян диагностический результат. При повреждённом optional capture сохраняется unsealed с manifest_projection_input_invalid и доступным run identity; данные не исправляются.

Ready materialization копирует bounded immutable raw в payload/, валидирует canonical manifest schema1, включает все payload hashes в manifest и hash окончательного manifest в checksums. Нет hash recursion или overwrite; source inventory сверяется до/после. Эту ветвь проверяет synthetic storage fixture, **фактического scientifically valid sealed run пока нет**. Synthetic facts/versions/block1 существуют только в unit fixture; production projector их не подставляет.

`verify` — только storage_integrity_only: exact member set, metadata types/identity, checksum, manifest↔payload inventory. Он не аутентифицирует автора и не переоценивает научные/source условия forged bundle. Scientific/source verification повторяется через verify_run с evidence roots и закреплённым tool commit. Во всех выводах research_results/H1/H2/scientific_eligibility_verified false.

## Actual offline evidence

`tmp/t15-canonical-unsealed-normal-20261015` создан из существующего actual normal raw. Concrete blockers включают generator fail, missing job/source/precision, machine virtualization и runtime/resource coverage unknown. commit/block/virtualization остаются null в projection, manifest/payload отсутствуют. Повторная storage verification PASS4files/unsealed; raw не изменён.

`tmp/t15-canonical-unsealed-interrupt-20261015`: explicit exit1/unsealed, execution FAIL и timeline FAIL сохранены, generator/events/collection unknown не переименованы в valid. Storage verification PASS4files; raw не изменён.

`tmp/t15-canonical-source-bound-20261015`: existing full source chain повторно проверена offline и source gate PASS. Projection содержит фактический build commit `58389f1509dff9a20bb9b8b67d3a1e79877e9d5c`, dirty=false; он проверен против build-provenance.json, а не HEAD. Остальные machine/job/precision/coverage prerequisites отсутствуют, generator quality FAIL, поэтому output остаётся unsealed. Storage verification PASS4files; source proof не повышает прочие gates.

В отдельной copy `tmp/t15-canonical-malformed-vn64sppx/raw` environment-before заменён на `{}` и receipt SHA пересчитан. Production verifier отражает environment/runtime/resource contradictions, materializer сохраняет конкретный unsealed report вместо KeyError. Original normal inventory повторно проверен и не изменён. Никаких новых нагрузочных экспериментов для этого offline milestone не выполнялось.

## Review и проверки

Fresh whole-boundary review нашёл3P2; regressions воспроизводят ошибки и проверяют исправления. Target fd теперь открывается только после успешного source open: injected IO failure не оставляет descriptor/staging/published output на Windows. Bad optional evidence → unsealed. Rehashed неверный projection status/fields rejected; blockers и metadata identities типизированы. Metadata bytes, используемые для validation, связаны с проверенными hashes.

Python153tests PASS, включая6canonical tests: blocked facts, pass-labels-without-facts, ready synthetic storage copy/nonrecursive checksums, corruption/extra members, destination внутри source, existing/empty destination untouched, optional malformed capture и cleanup failure. Workflow YAML parse PASS; actual normal/interrupt/source-bound envelopes проверены. Go не менялся, повторный Go/race не требовался. Local Linux Python check недоступен из-за отсутствующего referencing; hosted pinned Python stage проверяет Linux/no-replace semantics после push.

Предыдущий fa62d6b/CI38721597603 all3SUCCESS подтверждён. Новый CI добавляет actual normal/interrupt/compiled-CLI unsealed materialization, source-commit equality и unchanged original inventory; результат фиксируется отдельно после push.

## Команды

`python -m scripts.canonical_manifest seal --input <raw-run> --output <fresh-envelope>` — exit0 только sealed, exit1 unsealed либо ошибка (при unsealed envelope опубликован со статусом). При source verification добавить все три `--source-build-root`, `--source-binary-root`, `--source-runner-root`, а также `--source-repo`/`--source-go` при необходимости. Готовый trusted report или произвольный commit через CLI не принимаются.

`python -m scripts.canonical_manifest verify --input <envelope>` — exit0 при корректной storage structure, включая честный unsealed. Не заменяет `python -m scripts.verify_run --input <envelope>/payload` с исходными source evidence. `--max-files`, `--max-bytes` задают bounded payload limits; каждый metadata/checksum≤8MiB, источники не исправляются и output не перезаписывается.

Следующая работа — native/batch verification, canonical job identity из проверенного prepared plan/ledger и immutable per-attempt index, затем полная T14/T15 acceptance. Actual main readiness по-прежнему требует measurement/machine/precision prerequisites T16/T19 и отдельного бюджета серии.
