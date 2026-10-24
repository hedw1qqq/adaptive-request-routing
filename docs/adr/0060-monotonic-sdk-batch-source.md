# ADR0060 — explicit SDK source в functional Compose batch

Принято24.10.2026 как scoped senior-architect plan после ADR0059. Core implementation выполнена; actual batch acceptance ещё ожидается. Цель — использовать уже работающий Compose SDK coordinator в серийном batch, зафиксировав одну shared executable dependency и запретив смешение clock modes. Routing, workload, математические методы, schedule/job identity, exclusions и scientific gates не менять.

## Фактическая граница

До изменения `ComposeBatchOptions` не имел MonotonicReference, CLI — --monotonic-k6, readers принимали только stock batch. Теперь source явно проходит через CLI/parent/Compose adapter, SDK parent/child валидируются отдельными schemas и exact reference. Registration.go по-прежнему регистрирует n/phases/E09 rates, а не generator executable: не смешивать эти две ответственности. Single-run source reader и optional SDK evidence propagation приняты в merged PR34 (fc14840).

Core checks: полный Python suite400tests OK/3Windows skips, Go tests/vet/build, Linux full и external consumer race PASS. Synthetic source/index/archive/restore vectors не являются actual batch evidence. Следующий шаг — committed image/runner, two-run SDK CLI, SDK SIGINT и stock regression, затем independent audits.

## Wire и владение

| Mode | Parent receipt kind | Child receipt kind | Shared reference |
|---|---|---|---|
| Default stock | functional_batch_execution | owned_compose_functional_execution | Отсутствует |
| Explicit SDK | functional_monotonic_batch_execution | owned_compose_monotonic_functional_execution | producer-reference.json в batch root, hash в receipt |

SDK parent имеет clock_source=k6_go_monotonic_spike_v1. Default parent не получает новых полей и сохраняет прежний decode. Новый closed parent contract проверяется отдельно; legacy reader должен отвергать SDK kind. Source selection принадлежит runtime receipt/dependency capture, не statistical Plan/PlanOptions: ожидаемый schedule и compiler replay остаются независимы от deployment mode. Перед main study runtime source фиксируется вместе с preregistration, но этот functional шаг не выполняет freeze T19.

`ComposeBatchOptions.MonotonicReference` и `BatchRuntimeOptions.MonotonicReference` optional; nil=stock. CLI --monotonic-k6 загружает reference до artifacts, передаёт один согласованный source в backend и parent runtime. Поля reference deep-owned/copy; source bytes/descriptor проверяются до создания parent directory и после joined batch **до** определения final receipt status. Validate остаётся pure/no-IO. SDK binary не копируется в каждый run; один сохранённый shared dependency из ADR0058 уже доступен.

`ComposeBatchInvoke` передаёт owned reference в существующий RunCompose; новый producer/relay/runner не создавать. Каждый producer получает отдельный epoch; batch не объединяет ns timelines разных процессов. Перед признанием child observed проверяются ожидаемый kind/clock_source и exact captured reference parent↔child. Стоковый child в SDK batch или обратное — fatal mismatch, без fallback/retry. Parent+child clocks не выводятся только из returned kind.

## Совместимость и артефакты

Существующие schedule/ledger/assignment/run IDs, budgets, cooldown, external-invalid ≤2 и cancellation semantics прежние. Дополнительная bounded reference metadata учитывается в parent reserve; complete SDK receipt требует её hash, partial/IO-failed receipt сохраняет честную неполноту. Parent reference фиксируется один раз; per-run references продолжают сохраняться существующим coordinator.

Python batch audit/retention/index/canonical readers принимают новый parent kind строго, проверяют parent reference и согласованный child mode. `verify_run` и source binding переиспользуются. Missing SDK/source evidence UNKNOWN; corrupt/mixed source FAIL. Scope batch source capture отдельно от полного source PASS каждого run, independent compiler proof, resource/precision gates и scientific eligibility. Native batch здесь не добавляется.

## Реализация и проверка

1. Добавить bounded parent SDK contract и optional options/copy/check; обновить child receipt validation с явно ожидаемым mode. Сначала negative unit vectors: malformed/mutated reference, wrong child mode/source/reference, caller mutation, cancellation и IO failure; legacy tests сохранить.
2. Провести reference через Compose adapter и CLI preflight; SDK parse/hash failure не создаёт artifacts/containers. Использовать existing reference shape/load/check и RunCompose.
3. Расширить Python batch/retention/index/canonical helpers и fixed vectors: omitted/foreign parent reference, mixed child, partial receipts, unchanged stock outputs. Не ослаблять UNKNOWN и не превращать completed в valid.
4. Go tests/race и Python contracts, затем actual two-run SDK batch и SDK parent SIGINT с independent raw/hash/clock/daemon cleanup audit; один actual stock regression. Сохранить каждый failed predecessor. Полная source-chain проверка выбранного SDK batch должна использовать existing explicit proof roots.
5. Обновить status/handoff/Issue16 и actual evidence. После интеграции перейти к нормативной calibration/headroom/warmup и limited matched pilot, без повторного source scaffolding.

Риски: несовпадающие pointer copies parent/backend; late guard после уже записанного completed receipt; неверный child schema; потеря aborted/partial data; неучтённый metadata budget; aliasing/повторный запуск после cancel. Существующая линейная orchestration и one-attempt semantics сохраняются. Main budget, C_ref, native H2 precision, resource brackets и independent backup остаются открыты.
