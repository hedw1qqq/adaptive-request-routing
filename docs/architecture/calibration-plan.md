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
