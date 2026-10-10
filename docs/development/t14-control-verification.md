# T14 — исполнитель control timeline

10.10.2026. [ADR0011](../adr/0011-control-timeline.md). Реализован отдельный `internal/experiment.Controller`; полного научного runner пока нет.

Commits e22e779/61946fc; [CI38082769842 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38082769842) по всем3jobs: Go/vet/build/race/consumer, schemas/Go→Python control fixtures/k6 и container-functional. В logs подтверждены76timeline rows,140k6assertions и72CLI/Python/k6job fixtures.

## Реализованное поведение

`NewController(runID, []AdminTarget, ControlOptions)` сохраняет собственную карту уникальных HTTP admin origins. `Initialize(ctx, Config)` проверяет и копирует весь config, применяет полный `initial_states` параллельно и разрешает measurement только после всех корректных ACK и успешного recorder. `RunEvents(ctx, TimeAnchor)` использует этот неизменяемый snapshot, ожидает фактический host phase origin и параллельно отправляет targets одного события. Каждый batch разрешён один раз; заранее проверяются collisions `(target,event_id)` и лимит4096commands. Ошибки preflight ничего не отправляют. Новая попытка требует fresh процессов и нового controller/run_id.

HTTP PUT имеет собственный transport без environment proxy, redirects, keep-alive/replay и retries, timeout `(0,5s]`, response/header limit8KiB. Проверяются MIME, strict schema/JSON, exact run/event/state echo, UTC≤9fraction digits и nonnegative boot offset. Реплика действительно применяет состояние через существующий admin v1; внешний HTTP/public routing contract не меняется.

Applied rows содержат host send/read-complete bounds; planned offset и reported server UTC их не заменяют. Failed command сохраняет attempted/sent/полный полученный ответ, но actual bounds=null; неизвестное применение не выдаётся за отсутствие fault. Отмена до отправки имеет attempted=false и null timestamps. Initialization и measurement имеют разные phase origins. TimeAnchor обязан сохранять Go monotonic component, nullable uncertainty переносится отдельно. Close отменяет ожидания/IO; owner затем join активную операцию перед освобождением recorder/process adapter.

ProcessControl — проверяемый адаптер stop/start, реализация Docker ещё отсутствует. Fake в тесте подтверждает только контракт. Start не подтверждает readiness. Даже nil result адаптера после context deadline не считается bounded successful ACK. Recorder получает независимую копию; disk error возвращается вместе с rows, подтверждённое применение не переписывается в failed.

## Проверки и ревью

- RED до реализации: отсутствующий Controller; затем отдельные воспроизведения потери cancellation cause, принятия wall-only anchor, late process ACK и дробного UTC сверх ns precision. Исправления проверены регрессионными тестами.
- Реальные `httptest` HTTP admin handlers Pool: initial heterogeneity, многорепличная degradation/recovery и deterministic record order. Барьер проверяет параллельность targets.
- Negative ACK: HTTP status, missing/duplicate/case/null/trailing/oversized JSON, MIME, run/event/nested-event/multiplier/availability/probability echo, UTC и boot offset; timeout/redirect/connection-close без повторной отправки.
- Отмена initialize до dispatch, future event cancellation, Close pending scheduler, immutable input/output ownership, sink failure и ledger bound до dispatch; fake stop failure/start success/late adapter ACK; fixed host clock separates planned/actual/anchor intervals.
- Windows `go test ./...`, `go vet ./...`, `go build ./...` и внешний consumer; Linux WSL `go test -race ./...`; Python18unittest. После корректировок ревью проверки повторены успешно; focused Controller/timestamp suite дополнительно прошёл5повторов.
- Go exports **19 synthetic JSONL fixtures /76rows**, Python strict timeline schema и relational validator принимают их. CI повторяет эту связку из checkout. В fixtures нет исследовательских latency estimates или pilot precision evidence.

Ревью по pr-review-expert: область влияния — новый internal executor и ещё не использовавшаяся writer схема timeline1. Public routing/HTTP/admin v1, policy formulas, jobs/order и workload не изменены; новые зависимости не добавлены. Исправлены late process ACK, несовпадение Go/Python UTC parsing и silent replacement invalid UTF8 в ACK (негативный тест с legitimate U+FFFD run ID). Открытых блокирующих замечаний к этому milestone не обнаружено; это локальное ревью, не независимое внешнее заключение.

## Что остаётся

Следующий adapter milestone реализован отдельно: [OwnedDocker evidence](t14-docker-verification.md), [ADR0012](../adr/0012-owned-docker-process-control.md). Fake-only ограничения выше относятся к этапу ADR0011; real stop/start до traffic теперь проверен. Полный producer anchor/collector/O08 этим не закрывается.

Интеграция готового adapter с полным runtime; actual k6 producer anchor и bound его связи с host; warmup/barriers, lifecycle/resource checks, raw collection/boot correlation, repeats/interruption/two-invalid-attempt stop. Runtime сохраняет rows даже при recorder failure и помечает run invalid. H1 uncertainty gate включает host bounds **и** anchor error; nil запрещает timing claim. H2 absolute precision неизвестна, `h2_eligible=false`. T14/AC08/AC10 открыты.
