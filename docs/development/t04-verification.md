# T04 — bounded HTTP-реплика

10.10.2026. `internal/replica` владеет фиксированными worker, конечной FIFO и полной заменой admin state. В `cmd/replica` отдельные data/admin listeners, bounded HTTP bodies, signal shutdown, неблокирующее enqueue JSONL. Сеть и запись не выполняются под pool lock. Библиотека routing не импортируется репликой.

Unit/integration проверки: c=1 и c=3; Q=0/1/2; переполнение; удаление отменённого queued job; освобождение executing slot после отмены; FIFO dispatch при c=1; захват multiplier при service start; event ID replay/conflict; предел 4096 admin IDs. Stateless class/fault mapping зависит от seeds/index/event ID, а не порядка goroutines. CPU — фиксированное число операций; golden fixture 100 операций, seed1001/index4 даёт d3578a09fca91e90. Это fixture корректности, не результат измерения производительности.

Raw terminal event ровно один на valid accepted/rejected job. Queue/service stages отсутствуют у rejected/queued-canceled jobs. Writer overflow и write errors проверены отдельными тестами; потеря данных делает завершение ошибочным. Invalid request не считается выполненной работой. Readiness не зависит от заполнения очереди или latency-only multiplier.

Проверены `go test ./...`, `go vet ./...`, Linux Go1.27.2 `go test -race ./...`, `go build ./...`. Linux binary проверен как отдельный процесс: POST work, PUT admin, SIGTERM/drain. Work/admin ответы и единственный replica JSONL event проходят schemas v1. Hosted CI фиксируется отдельно в Issue/PROJECT_STATUS после получения conclusion.

Не выполнено в T04: контейнерный стенд, Prometheus metrics и dashboards, runner, исследовательская калибровка/pilot. Ограниченная очередь не ограничивает TCP connections; HTTP admission/connection resources будут проверяться при интеграции и нагрузке.

## Follow-up: mutex contention timestamps (review 10.10.2026)

Follow-up patch records FIFO admission time after acquiring the pool mutex and captures service end immediately after `Execute` returns, before waiting for the mutex again. This prevents unrelated lock contention from being counted as replica queue or service demand. Rejected requests take their admission/end timestamps inside the same decision lock; invalid/prevalidation requests remain outside that timing contract. Regression tests `TestAdmissionTimestampExcludesEntryLockContention` and `TestServiceDurationExcludesCompletionLockContention` cover the boundaries. GitHub CI results for the review branch must be checked independently; no scientific measurements are claimed.
