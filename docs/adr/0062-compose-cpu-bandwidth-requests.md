# ADR0062 — CPU bandwidth в созданном Compose snapshot

26.10.2026. Принято, scoped plan по senior-architect; закрывает конкретный readback gap из [ADR0061](0061-equal-direct-calibration.md). Формулы, public routing API, RunConfig и protocol2 не меняются.

## Решение и граница

Main builder не задаёт cpus/cpu_quota/cpu_period. Live VerifySettings должен прочитать HostConfig.NanoCpus/CpuQuota/CpuPeriod того же owned container/image и отклонить неожиданное bandwidth ограничение. Требуются NanoCpus=0, CpuQuota∈{0,−1}, CpuPeriod≥0; это подтверждение отсутствия собственного bandwidth limit в HostConfig, не измерение inherited cgroup limits, CPU frequency или изоляции host.

Здесь `cpus` — свойство Compose service для bandwidth limit; `resources.*.cpus` в RunConfig остаётся строкой CPU set и разрешено без изменений.

Новая optional группа settings.json: `cpu_bandwidth={nano_cpus,quota_us,period_us}`, все значения целые int64. В новом live ответе группа обязательна и строго разбирается: missing/null/partial/unknown/alias/duplicate/bool/float fields не превращаются в0. Указанные limit keys в resolved Compose main spec запрещены: они не входят в действующий builder/RunConfig. Existing image/identity/mount/env/network/port guards сохраняются.

Старые snapshots без группы остаются читаемыми. Python runtime/resource audit получает policy runtime_resources_v2: отсутствие группы даёт `<component>.cpu_bandwidth_not_observed` и UNKNOWN resource evidence; явная некорректная или противоречивая группа — FAIL. Не дописывать0 в старые raw. Source/provenance PASS не переопределяется этой ресурсной проверкой.

## Затрагиваемые места

- internal/experiment/compose_settings.go: selected inspect projection, strict group validation и typed optional snapshot; builder output не изменяется.
- scripts/runtime_resources.py: строгая проверка группы, per-component observation/reasons и новый policy hash; существующие canonical runtime/resources/coverage gates сохраняются.
- Go settings unit tests и Python runtime tests: отсутствие/искажение/неожиданные limits; legacy UNKNOWN; допустимые unlimited representations; unchanged ownership/privacy guards.
- Existing actual Compose owner/run CI oracles: проверить, что новые snapshots содержат группу и принимаются независимым Python helper. New performance load для этого не нужна.

## Проверка и риски

Сначала regression negatives, затем focused Go/race и Python tests; CI делает real owned Compose capture и fresh raw audit. Не запускать локальные capacity measurements без новой readiness автора. Optional wire group не делает legacy evidence полным; policy version/hash явно меняется. Snapshot снимается при создании перед Start, поэтому readback не доказывает enforcement/coverage всего measurement interval. C_ref, resource/scientific eligibility и independent backup автоматически не повышаются.

Checklist: implement Go projection/guard → Python missing/contradiction semantics → cross-language oracles → existing regression suites/CI → обновить status/handoff/Issue16 с фактическими evidence.
