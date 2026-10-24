# T16: source binding Compose SDK run

24.10.2026, [ADR0059](../adr/0059-compose-sdk-source-binding.md). PR33 merged2325f0bb987eb023d79924789b5c5bb4da988a71 после exact-head769e95b CI40038030549: go/schemas/container-functional SUCCESS. Ниже инженерная проверка, не исследование H1–H3.

## Реализованный контракт

Existing app/image/runner binder принимает optional `sdk_evidence` с ровно тремя explicit local roots: `rebuild_root`, `source_root`, `dependency_root`. CLI source_binding/verify_run/canonical_manifest/batch_verification передают одну группу `--sdk-rebuild-root`, `--sdk-source-root`, `--sdk-dependency-root`; она требует app/binary/runner evidence. Partial group отклоняется. Без неё SDK source остаётся UNKNOWN; native SDK source binding пока не поддерживается.

SDK proof/dependency сверяются с original run reference без открытия записанных там путей. Проверяются binary/descriptor identity, committed builder/overlays/selftest/image-lock hashes, readonly executable mount, desired и actual entrypoint/args/settings, pinned base image и пять private/consumed JS copies. SDK build commit может отличаться от app commit при точном совпадении этих inputs. App/image/runner сохраняют единую commit chain. Late guards повторяют проверки run/source/proofs. Missing evidence → UNKNOWN; повреждение/explicit failed build → FAIL, включая app failure при отсутствующей SDK dependency.

## Actual evidence

Штатный TestRunMonotonicComposeLive mode=cli использовал подготовленный source769e95b: image sha256:0801fcd53685e51d25fcfcbe87747c8190c189a4ffe0f2dce1853d8db4b9a346; runner SHA-256 b760908d8ee4d21fe0d7fbfb0cb8b7af12dd5168edd9f23097047a9316977c35; shared SDK aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14 и original descriptor из ADR0058.

Run compose_run_7637c3e1dbf0 сохранён в `experiment-data/functional/sdk-source-bound-cli-20261024`,58payload hashes. Independent raw/hash/config/clock/daemon audit:390planned=390actual,0drops/0gap;390clients=390router reservations/attempts=390physical terminals. Outcomes:327success,63queue_full. Cleanup подтверждён fresh query того же daemon. Это короткий functional fixture на shared host, не сравнение алгоритмов.

Standalone binder и general verify_run: **source PASS**; app runtime/input/clock/events также PASS. H1/H2 eligibility false. UNKNOWN: частичная engine collection; environment/runtime missing fields; auxiliary actual GOMAXPROCS/affinity; generator missing_right_bracket; precision и measurement_completion. Source PASS не заменяет эти gates.

Первый audit выявил stock-only запрет observed generator entrypoint/command. Actual SDK settings содержат эти поля; debug trace и failed audit сохранены. SDK branch теперь требует exact observed settings и read_only=true, stock branch прежний. Negative vectors покрывают missing/foreign execution/mount/settings, wrong inputs, failed/missing evidence и передачу SDK group тремя frontends.

Canonical projection сохранила UNKNOWN и убрала только source blocker. На /mnt/c публикация остановилась с renameat2(RENAME_NOREPLACE) EINVAL. Тот же штатный seal выполнен в Linux /tmp, затем четыре metadata files перенесены через Windows no-replace publication в `experiment-data/functional/sdk-source-binding-envelope-20261024`. Native/Windows hashes и storage verification совпали; **UNSEALED**, scientific flags false. Verification SHA-256 fbc24e62990a77a98d8c2e60f7de0b38fae81b13481876a1af0bfbd43587f4e2; projection SHA-2561c7cae5c64e955802b82e032728b493bb58a0117ab80e0aff13575ef5a8528b2. Unsafe rename fallback не добавлен; temporary Linux metadata не является backup.

## Среда и проверки

Для WSL подготовлен local Python3.12.1, python-build-standalone20240107, published archive SHA-25674e330b8212ca22fd4d9a2003b9eec14892155566738febc8e5e572f267b9472. Schema dependencies установлены offline из wheels по requirements/schema.lock. Interpreter: `/home/igor/.local/share/arr-toolchain/proof-venv-3.12.1-20261024/bin/python`. Системные пакеты не менялись; default WSL Python3.10 не соответствует pinned rpds-py>=3.11.

Full Windows Python395tests/3skips PASS; после дополнительных regression cases — final Linux focused35tests/0skips PASS. Actual Go race fixture PASS. Первый full suite прерван пользователем и не имеет PASS: его empty interrupted log сохранён отдельно от completed v2. Новая ветка требует exact-head Linux CI/review.

Все raw roots внутри `experiment-data/functional/`: sdk-source-bound-cli-20261024; sdk-source-binding-audit-20261024; sdk-source-binding-debug-20261024; sdk-source-binding-audit-v2-20261024; sdk-source-binding-projection-20261024; sdk-source-binding-projection-debug-20261024; sdk-source-binding-projection-native-20261024; sdk-source-binding-publication-20261024; sdk-source-binding-envelope-20261024; source-binding-environment-20261024. Failed attempts сохранены. Local catalog/checksums: `experiment-data/manifests/t16-sdk-source-binding-20261024.json` и `.sha256`.

Каталог повторно проверен:150files/72 471 785bytes, SHA-256 ccb4ca83df64f40d686274c5713d3bdda6f2f518ffe3a75696e71b78d6e53f19. Два linked input catalogs ADR0058/подготовленной app chain также перепроверены по всем files. `sdk-source-binding-review-20261024` сохраняет actual fixture/logs, interrupted/completed suite logs и exact verifier/test sources; base commit/dirty status указаны явно, verifier worktree не назван application commit.

Следующее: SDK batch execution/dependency registration и actual bounded batch, затем normative calibration/headroom/warmup/matched pilot. Передача optional evidence в batch verifier не означает завершение batch registration. C_ref=null; T15/T16/T17 In Progress; independent backup не выполнен по решению автора. Main series не запускалась.
