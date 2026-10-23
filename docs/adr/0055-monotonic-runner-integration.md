# ADR0055 — explicit SDK source в общем native/Compose runner

Принято23.10.2026, scoped senior-architect plan после ADR0052–0054. Реализуются оставшиеся coordinator/creator/CLI связи; новые algorithms, transport attempts и scientific gates не вводятся.

## Опции и артефакты

NativeRunOptions и ComposeDeploymentOptions получают optional MonotonicReference; nil сохраняет весь legacy path. Reference копируется до async работы, проверяется до artifacts/network mutations и после joined producers/collectors/cleanup перед receipt publication. Native Binary совпадает с reference.Path. Pure BuildComposeDeployment проверяет shape/path/source identity без IO; RunCompose выполняет фактический Check.

Mono receipt имеет отдельный kind (`native_monotonic_functional_execution` / `owned_compose_monotonic_functional_execution`) и clock_source; legacy kind/wire не меняется. Отдельные source/binding payloads `producer-monotonic-anchor.json`/`producer-monotonic-binding.json`, общий client-event и mono summary DTO, metadata `producer-reference.json`. Unknown record kinds отвергаются, а не попадают в client JSONL. Shared producer monitor/phase cancellation/completion relation сохраняются; internal phase result нормализует только TimeAnchor/conditional width, без coercion source timestamps.

SDK executable остаётся explicit external immutable dependency с descriptor/size/hash/version reference, read-only bind оригинального host path и pre/post guards. Не копировать66MB в каждый run без необходимости; будущие retention/source readers должны сохранять/разрешать dependency отдельно до scientific acceptance. SourceVerified=false; отсутствие бинарника при offline audit не заменять guessed source pass. Settings inspection проверяет requested/observed bind и command; base image не выдаётся за источник SDK binary.

## Creator/CLI

В mono deployment generator entrypoint=/arr-k6, command=monotonicGeneratorArgs, ARR_MONOTONIC_BOUND=1, private ns endpoint; SDK readonly mount. Relay получает explicit clock-source flag, readiness ожидает ровно mono shape. Creator захватывает закрытый набор imported scripts: core/workload/monotonic-core/monotonic-bound-core/monotonic-bound-workload, сохраняет до/после hashes. Legacy набор остаётся прежним. Ресурсы, сети, auth, settings/startup/boot и cleanup общие.

CLI `--monotonic-k6` явно задаёт SDK executable и вызывает существующий reference loader. Default script native выбирается соответственно mode; explicit несовместимый script не получает fallback. Source files/конфиг/настройки не изменяются по результатам нагрузочной проверки. Начать с одиночных functional API/CLI runs; batch и full provenance/runtime/canonical readers требуют отдельной завершённой приёмки, не объявлять их готовыми автоматически.

## Проверки и порядок

1. Негативные preflight/native tests: ref/path/hash/unknown records до IO/mutations; unchanged legacy; typed payload names/receipt kind.
2. Pure deployment/creator/settings/readiness tests: exact source mode, readonly mount/commands/env/import closure; malformed/mixed source rejected; source late guards.
3. Existing native/Compose monitors используют mono typed await/binding; callback persistence before event barrier и failure/cancel joins.
4. Actual SDK через общий RunNative/RunCompose/CLI, реальные router/replicas, raw client/router/physical reconciliation и lifecycle/cleanup. Retain interrupted/failed attempts. Single functional run не calibration или hypothesis result.
5. Full Go/vet/build/race/external consumer и Python/cross-language checks, default/legacy regression; обновить handoff/tasks/criteria. Затем independent verifier/source/runtime/retention integration до valid pilot/freeze.

ClockErrorBound/H1/H2/source/resource/science flags остаются false/null; C_ref/precision/headroom не выводятся из functional completed. Main series отдельно требует prerequisite evidence и бюджета.
