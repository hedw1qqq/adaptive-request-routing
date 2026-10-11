# ADR 0016 — native producer lifecycle и bounded streaming

11.10.2026. Scoped senior-architect plan T14. Решение сохраняет routing/HTTP v1, schema1/protocol2 и научные contrasts.

## Граница и контракт

После Initialize ACK runner запускает один native k6 через internal `StartNativeProducer(ctx, options)`. Options: run ID, absolute/local k6 executable, workload script, frozen load-plan path, отдельный explicit k6 config path с ровно `{}`, обязательные stdout/stderr artifact writers, record callback и явный stdout storage budget. Требуется deadline parent context. Путь/plan/config валидируются до запуска; pinned k6 version 2.3.0 проверяется отдельным bounded вызовом. Explicit config исключает чтение пользовательского HOME config (проверено pinned `run --help`; `--config -` не поддержан actual binary и не используется). Environment ограничен нужными OS variables и двумя owned ARR variables; inherited K6/ARR overrides не используются. Нет shell, retries или автоматического повторного запуска.

Producer владеет private loopback clock listener, ProducerClock и child process. `AwaitAnchor(ctx)` возвращает source + host monotonic receipt только после успешного сохранения записи. `Clock()` используется в существующем RunProducerEvents. `Wait(ctx)` наблюдает результат; timeout наблюдения не перезапускает процесс. `Close()` отменяет и joins свой child/listener; повторное Close безопасно. Parent cancellation тоже завершает ownership lifecycle. Этот milestone не создаёт Docker resources, не выдаёт run/collect seal и не аттестует scientific eligibility.

Stdout сохраняется без преобразования, затем разбирается incremental writer с максимумом64KiB на строку; весь вывод в памяти не копируется. Stderr сохраняется отдельно, максимум16KiB; stdout ограничен explicit budget. Record callback получает independent payload, kind(anchor/client/summary) и receipt; callback вызывается serially, без locks. Writer/callback обязаны иметь bounded IO; production file recorder следующего runner не должен выполнять network IO. Любая запись/parse/overflow ошибка отменяет child, возвращается после join. EOF без newline для последней корректной строки допустим.

Принимаются pinned k6 JSON log envelopes и plain ARR_SUMMARY. Повторные/невалидные ключи, UTF8/JSON, error log, неизвестный ARR marker, неверный run ID, client до anchor/после summary, повтор anchor/summary, отсутствие anchor/summary при успешном exit, несовпадение summary terminal/actual/iterations с числом сохранённых client events invalidates запуск. Drops сохраняются; положительный dropped_iterations сам по себе не превращается в parse error или success eligibility. Unknown ordinary diagnostic lines сохраняются как raw. Request uniqueness/full physical reconciliation/storage hashes остаются T15; stream counts не доказывают их.

## Риски и проверки

Source receipt фиксируется при чтении полной строки до recorder IO; disk delay не заменяет source origin и не даёт clock accuracy. One-shot channel сохраняет только один anchor. Artifact errors не замалчиваются; failed raw остаётся у owner. Cancel убивает только свой native child, WaitDelay ограничивает inherited pipes; запуск Docker через этот native API запрещён (убийство CLI не равно остановке container). Dedicated Docker producer потребует verified ownership adapter, отдельного адреса listener и teardown.

Checklist: RED stream/lifecycle tests → parser/adapter → GREEN; real helper child live anchor before exit/cancel/nonzero/overflow/missing summary/recorder errors; actual pinned k6 с owned probes и real replica fault, заменив test-only capture; full Go/vet/build/race и cross-language schemas; обновить interfaces/handoff/status/T14. Полный scientific runner остаётся обязательным.
