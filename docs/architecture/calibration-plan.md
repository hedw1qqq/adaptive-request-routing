# T16 — ограниченная калибровка на локальном ПК

22.10.2026, scoped plan по senior-architect. Автор выбрал Windows/WSL/Docker Desktop и local-only storage. Нормативные methodology/metrics/protocol2 и алгоритмы не меняются.

## Ближайшее изменение

`scripts.calibration_direct` запускает **одну** выбранную replica без router, существующий pinned k6/workload.mjs и bounded FIFO/workload. Reuse compose_functional для pinned images, fresh project ownership, команды/порты/readiness/cleanup и parser; replica_observation/cohorts для offline проверки/расчёта. Новый coordinator общего назначения, Go service или raw schema не нужен. Отдельный Compose override задаёт explicit worker/queue/demand/seeds, guest CPU sets, quotas/memory и generator VUs; base functional Compose не редактируется.

Входы: replica ID, rate, warmup/measurement duration, VU, seed и непересекающиеся guest CPU sets. Validate до mkdir/start, ограничить число запросов/время/размер данных. Output: свежий experiment-data/calibration/<id>, exact plan/override/resolved Compose, observed source commit/dirty status, image ID/settings, engine/runtime observations, original k6/stdout/stderr и replica boot/terminal/shutdown rows; descriptive report, manifest/SHA. Retain failures и cleanup report. Source commit observation не attestation, guest affinity не отсутствие host contention, checksums не backup.

Direct clients сопоставляются с physical replica по request_id; router rows отсутствуют и не синтезируются. Missing terminal/boot, duplicate ID, writer loss, malformed responses или generator accounting contradiction не становятся PASS. Обычные SUT errors сохраняются как исходы. Когорты выбираются по client send offsets [warmup,end), drain completion включены; nearest-rank full-call/native интервалы не смешиваются. Native absolute error остаётся unknown.

## Проверка и ограничения

- Unit/negative tests: rate/time/VU/event/CPU bounds до mutations; exact endpoint/commands; client↔physical IDs/outcomes и dropped/accounting completeness; hand-known cohort arithmetic и failed observation не success.
- Реальный bounded direct probe: сначала200rps,10s warmup+20s measurement,32VUs, replica c4/Q64/demand10ms; guest CPU0 и generator8–11 (проверить наличие на daemon), quotas1/2CPU, memory512MiB/2GiB. Это engineering probe; VU32 **не** утверждается выбранным по capacity methodology или пригодным для основной серии.
- First probe проверяет путь и даёт реальные наблюдения для следующей сетки. Окончательная C_ref требует direct sweeps каждой реплики и четырёх равных одновременных потоков, pass/fail bracket≤5%, всех трёх повторов и generator headroom; этот single-target adapter их не подменяет. Затем overhead/warmup/accuracy и matched pilot1001–1003, V01/V08 из действительных inputs.
- Scientific E06b/O08, source/runtime qualification и precision gates остаются самостоятельными. Не объявлять T16 завершённой по одному probe; main/freeze отдельно.

## Implementation checklist

1. Реализовать bounded single-target adapter поверх существующих utilities, без изменения main runner.
2. Проверить inputs/reconciliation/calculation на малых данных и simulated failures.
3. Запустить один реальный probe; inspect raw/daemon cleanup, verify hashes и сохранить численные наблюдения с ограничениями.
4. По наблюдениям перейти к direct calibration grid и generator capacity; не повторять T18/готовые policy tests без дефекта.

## Следующий bounded шаг — быстрый endpoint и генератор

`--target-mode fast` использует ту же replica/HTTP/FIFO/256-byte response с deterministic demand1ns (минимальный допустимый positive delay), а не новый сервис. Это **near-no-op**, с ненулевыми timer/HTTP/logging costs; фактические queue/service spans и CPU реплики нужны для проверки, что endpoint не стал bottleneck. Default `replica` остаётся10ms. Профиль/seed/CPU/VU сохраняются явно; fast runs не входят в C_ref sweep и не подставляются в native H2 reference. Политики/API/schema main не меняются.

Опциональный `--observe-generator`: отдельный bounded observer thread вызывает существующий Docker CLI `stats --no-stream --no-trunc` для owned generator name и сохраняет supplementary JSONL с request brackets/raw CPU percentage/cgroup memory, включая unavailable attempts. Main stdout collector продолжает читать без пауз. Stop/join обязателен до manifest и cleanup; collector errors не маскируют generator failure. Docker memory usage не RSS, observer clock не client clock; sampling не attestation и не полный resource coverage gate. Default без observer сохраняет путь прежних replica probes.

Изменения: calibration_direct.py (input/mode/projection, observer lifecycle, descriptive queue/service); focused tests fast/default negative inputs, span arithmetic, joined observer failures и retained generator errors; CLI guide/status. Не создавать новый runner/verifier/service. Первый fast probe:3000rps,10+20s,512VUs, quota2CPU/2GiB generator на8–11 и quota1CPU/512MiB replica на0; target90000requests в существующем bound100000. После него проверить raw, settings, observed CPU/memory и endpoint spans. Это предварительная проверка диапазона, не окончательный headroom: frozen λ_max/VU, длительный sweep и repeatability ещё не установлены. Ordinary errors/drops/invalid сохраняются, C_ref/precision/scientific eligibility не повышаются.

Первый probe дал planned90000/actual87682/drops2051 (неучтённый pacing gap267), sampled CPU≈200% при quota2. Следующий **тот же** fast target/rate/VU/seed/memory/affinity, но generator CPU quota4 проверил предполагаемое ограничение по quota. `--generator-cpu-quota` — целое1–4, не больше размера generator CPU set; default2 сохраняет прежние profiles. Оба attempts/source snapshots сохранены, это не post-hoc изменение confirmatory config. Даже при устранении drops окончательный headroom остаётся отдельной T16 приёмкой.

Оба probes завершены, physical completeness/hash/cleanup подтверждены; quota4 убрала reported drops, но сохранила residual13. Общий generator end guard по [ADR0050](../adr/0050-generator-end-guard.md) исправляет runtime cutoff внутри имеющегося drain, без изменения logical demand/primary windows/tolerance. Изменены load/core.mjs+selftest, interfaces/guide; существующие Go resolution/verification contracts и источники raw прежние. Два контрольных quota4 attempts дали P=A90000/D0, но C89999/exit110 из-за backward client clock. Failure diagnostic во втором сохранил delta−1ms. Все attempts/планы/source snapshots/hash/cleanup сохранены, [подробности](../development/t16-calibration.md). Нагрузочные повторы данного профиля остановлены после двух consecutive invalid до clock diagnosis; separate clock-only4million reads без regression не accuracy PASS. Не менять clock source/schema или повторять до удачного исхода молча. Дальнейший clock-chain план при необходимости оформить явно; independent engineering может продолжаться.
