# ADR 0015 — producer binding и барьер measurement

11.10.2026. Scoped senior-architect plan T14. Existing HTTP/public routing/schema1/protocol2 и научные contrasts не меняются.

## Контекст и решение

ProducerClock.Bind возвращает host monotonic measurement origin, который может быть будущим из-за warmup. Controller.RunEvents принимает только уже наступивший origin. Полный runner обязан сохранять binding до measurement, ждать фазовую границу и не терять planned/not-attempted faults при отмене прогрева. UTC deserialization не может восстановить Go monotonic anchor.

Добавить internal `Controller.RunProducerEvents(ctx, clock, source, receipt, warmup)` → binding, timeline, error. Initialize и все ACK/recorder success остаются prerequisite до запуска producer. Method принимает тот же owned ProducerClock/run ID и source marker, вызывает one-shot Bind, затем отдельный monotonic barrier, затем общий event executor. `RunEvents` сохраняет прежнее требование past origin; метод для producer не принимает произвольно собранный/десериализованный binding.

Controller claims event batch один раз после identity/readiness checks. Невалидный source/Bind означает invalid run, повторить batch в том же controller нельзя. Nil clock/foreign clock и вызов до Initialize rejected до claim/Bind. Close/cancellation останавливают barrier и последующие commands; известная planned timeline возвращает not-attempted rows без sent/ACK/actual bounds даже если origin ещё будущий. Пустая events list всё равно проходит barrier; отмена не становится успешным measurement.

ControlOptions.RecordBinding — optional callback, вызывается один раз вне locks после Bind и до barrier/commands. Runner обязан предоставить bounded durable recorder в полном run/collect; nil допустим для caller-owned functional result, но не доказывает T15 seal. Callback получает independent copy. Его failure прекращает dispatch, underlying error возвращается, planned rows canceled после внутренней отмены run. State не replayed. Caller сохраняет source/raw до метода; binding persistence не подменяет точность часов.

## Контракты, границы, риски

Меняются internal experiment Controller/options, общий event executor и tests. ProducerBinding/timeline wire schemas не меняются; nil uncertainty/H1/H2=false сохраняются. Warmup поступает из validated LoadResolution/job, не выбирается по исходу. Launch/listener/stream ingestion/Docker producer/resource lifecycle остаются ответственностью следующего runner adapter; этот метод сам не запускает k6 и не считает experiment завершённым.

Network/disk callback не вызываются под controller mutex; owner ограничивает callback IO. Callback cannot mutate returned binding/clock ledger. Отмена прогрева не выполняет будущие fault commands. Concurrent producer/direct dispatch допускает только один claimed batch. На invalid source нельзя создать выдуманный origin/timeline; error сохраняет исходный raw через owner. При late arrival фактические command bounds отражают опоздание; precision/validity gates проверяются отдельно, ни conditional width, ни сам барьер не подтверждают H1.

## План реализации и проверки

1. RED tests: future barrier/no early dispatch, monotonic deadlines, binding persistence/copy, empty events; canceled/closed warmup and all planned not-attempted rows; bad identity/readiness/source/replay.
2. Refactor общий executor без изменения прежнего RunEvents contract; реализовать exact Bind→record→barrier→events. Проверить failure callback до command dispatch.
3. GREEN focused tests; real native k6 source/owned probes→phase barrier→real admin fixture во время producer workload, cross-language binding/timeline checks; existing contract/race suites.
4. Обновить interfaces/handoff/status/task evidence и GitHub. Не закрывать T14/O08/precision по одному barrier test; full lifecycle/collection остаётся обязательным.
