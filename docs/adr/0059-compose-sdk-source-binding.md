# ADR0059 — подключение SDK proof к source chain Compose run

Принято24.10.2026 как scoped plan senior-architect после ADR0058. Single-run реализация и actual source PASS подтверждены в [verification](../development/t16-sdk-source-binding-verification.md); SDK batch registration ещё предстоит. Цель — проверять всю app/runner/generator цепочку для `owned_compose_monotonic_functional_execution`, используя готовые build/SDK/dependency readers. Routing API, workload, clocks, phase durations и resource/precision policy не менялись.

## Наблюдаемая граница

CodeGraph и actual Compose raw подтверждают три stock-only ограничения `source_binding`: ранний UNKNOWN для обоих monotonic receipt kinds; фиксированный `workload.mjs`/path `k6`; проверка двух JS inputs вместо уже поддерживаемых `audit_generator_inputs(clock_source=...)` пяти. SDK Compose spec фактически использует pinned k6 base image, entrypoint `/arr-k6`, readonly bind этого executable и `monotonic-bound-workload.mjs`. Это отдельный источник executable, не доказательство использования stock k6.

Существующие app image/export/runner readers остаются общей основой. Новые source inputs готовятся штатными prepare_snapshot/build_image/capture_binaries/build_runner из explicit commit769e95b; результат подготовки не означает source PASS для какого-либо run. Для фактического подтверждения нужен новый bounded owned run именно с подготовленными image и runner. Прежние runs не переписывать под новый commit/image.

## Контракты и состояния

В existing `source_evidence` добавить необязательный `sdk_evidence` object с ровно тремя explicit local roots: `rebuild_root`, `source_root`, `dependency_root`. CLI предоставляет соответствующие три опции совместно; частичное указание отклоняется. Все offline consumers — verify_run, source_binding, canonical_manifest и batch — должны одинаково передавать эту группу. Не читать locations из raw reference и не копировать SDK binary в каждый run.

Для Compose SDK без этой группы сохранить UNKNOWN. При предоставленной повреждённой dependency/proof либо несовпадении identity вернуть FAIL. Отсутствующие обязательные proof files сохраняют UNKNOWN, явный failed build — FAIL. Native monotonic source binding пока остаётся UNKNOWN: его app/runner execution provenance здесь не подтверждается. Stock path сохраняет прежние проверки и не получает SDK fallback.

SDK proof возвращает scoped binary/descriptor identity и committed input hashes. Own SDK build commit может отличаться от app/runner commit: требуется точное совпадение значимых committed builder/overlay/selftest/image-lock hashes между snapshots. Это устраняет требование пересобирать неизменный SDK при каждом docs commit. App/runner/image сами продолжают требовать одну согласованную own-source chain.

## Проверки до source PASS

1. Общие committed app snapshot, image export/compiler, runner proof и before/after execution identity; run integrity/config/owned creation/cleanup и daemon binding не ослаблять.
2. SDK verifier и explicit retained dependency; exact identity с `producer-reference.json`, включая original descriptor SHA. Отдельно проверить readonly executable mount, exact `/arr-k6` entrypoint, actual generator-state path/args и контейнер/image/run identity. Base image остаётся pinned; отсутствие entrypoint observation нельзя восполнять только desired spec.
3. Все пять JS private/consumed copies и before/after capture сверить через существующий `audit_generator_inputs(clock_source=...)`, затем с app build commit. Проверить private relay app binary в общей image chain.
4. Повторить run/proof/dependency guards в конце. Canonical и batch projection должны связывать inventory именно проверенного run; scoped SDK PASS не является whole-run source PASS.

## Риски и проверка

Основные риски: принять desired spec за actual execution, случайно использовать stock binder, проигнорировать changed descriptor, ослабить legacy requirements или связать разные app/runner commits. Negative vectors обязательны для missing/partial/malformed roots, wrong binary/descriptor/overlay/entrypoint/mount/args/JS, invalid proof, late mutation и stock regression. Existing source tests сохраняются; SDK-specific tests дополняют их.

После focused Python tests выполнить один normal SDK Compose run с committed image/runner и independent audit, затем проверить explicit source/canonical projection. Отрицательные resource/precision/scientific gates остаются отрицательными. Batch registration отдельной зависимостью выполняется после подтверждения single-run shape; не создавать заново runner, builder, relay, collector или статистическую инфраструктуру.

## Порядок реализации

Сначала structured optional source options и dispatcher; затем SDK-specific execution/mount/JS checks на общей app/runner проверке; затем scoped proof identity/late guards; затем CLI/canonical/batch propagation и negative tests; затем actual bounded run и сохранение source report/raw hashes. Обновить handoff/status/Issue16 только по фактической проверке. C_ref/headroom/warmup/matched pilot — следующий измерительный шаг; main budget и T15 backup этим ADR не закрываются.

## Подготовленные входы

Штатная preparation завершилась: `experiment-data/functional/source-chain-inputs-20261024`, commit769e95b8c4253a42419fb67946430faecec16e15, 590 committed source files. App image sha256:0801fcd53685e51d25fcfcbe87747c8190c189a4ffe0f2dce1853d8db4b9a346; retained Linux runner SHA-256 b760908d8ee4d21fe0d7fbfb0cb8b7af12dd5168edd9f23097047a9316977c35. Image export/three binaries и runner compiler metadata проверены штатными readers; committed snapshot перепроверен отдельно. Каталог `experiment-data/manifests/t16-source-chain-inputs-20261024.json`:620files/98 371 023bytes, SHA-256 69d2b4a524e7f3badde59897b9652889e34743616da8e9dc3b7e2046ecdeb877. Пока ни один run не объявлен связанным с этой chain; source/research/backup flags false. Повторять сборку перед реализацией binder не требуется.
