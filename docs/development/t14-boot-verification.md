# T14 — проверка идентичности replica boot и полноты наблюдения

11.10.2026. Functional/synthetic evidence по [ADR0014](../adr/0014-replica-boot-observation.md), не научный эксперимент и не precision certification.

## Реализованный объём

Каждый Pool получает независимый boot_id; каждый physical terminal — уникальную положительную terminal_sequence. Startup record синхронно пишется до listeners; readonly GET/admin/v1/boot возвращает тот же immutable record. Shutdown count и writer counters пишутся после успешного HTTP/Pool/writer drain. Ошибка ServePair или незавершённый drain оставляет boot unclosed. Terminal rows и lifecycle markers разделяются collector, process-local offsets разных boots не складываются.

`audit_replica_stream` проверяет схему, run/replica/boot identity, unique request IDs/sequences, startup-before-terminal и отсутствие rows после shutdown. Concurrent sequence order допускается. Закрытый count должен покрывать весь1..count без gaps/losses. Missing shutdown означает physical_complete=false, tail_loss_count/missing_terminal_count=null; размер объявленного count не вызывает allocation proportional to count.

## Проверки

Windows `go test ./...`, `go vet ./...`, `go build ./...` и focused Linux `go test -race ./cmd/replica ./internal/replica ./internal/experiment` прошли. Pinned Python suite —25tests. Новые проверки:40concurrent requests с единственными sequence IDs, независимые boots, readonly HTTP endpoint, absent/null/invalid lifecycle fields, startup write failure до listeners, listener failure без shutdown marker, duplicate/foreign/stage-corrupted streams, unknown tail, count mismatch/writer loss и uint64-max count без огромной allocation. Listener failure test сначала воспроизвёл ложный shutdown marker, после исправления проходит.

Real Windows/desktop-linux `python -m scripts.compose_functional --control-check`, проект `arr-functional-09f9c431ecff`:

- initial ACK/degrade/recover/stop/start:8validated timeline rows; same owned container, новый StartedAt и отдельный readiness;
- replica4 boot IDs до/после различаются; до traffic старый boot в этом запуске успел закрыться graceful с count0, затем новый boot содержит44physical terminals;
- всего89client/router/replica terminals reconcile; все пять boot streams четырёх реплик закрыты без gaps/drops/write errors, physical_complete=true;
- Prometheus5targets и Grafana11panels API checks; новое browser rendering не выполнялось;
- owned cleanup выполнен, точный project filter пуст. Локальные ignored stdout/reports сохранены в tmp/arr-functional-09f9c431ecff; это не долговременный T15 archive.

`docker stop --timeout 0` не гарантирует SIGKILL: пустой процесс может успеть обработать SIGTERM. Поэтому этот успешный graceful restart не считается active-kill evidence. Auditor synthetic fixture проверяет missing shutdown; реальный kill под нагрузкой и независимое admission accounting ещё обязательны.

Commit6f19535: hosted [CI38126487102](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38126487102) SUCCESS во всех3jobs: go (включая all-race/build/external consumer), schemas (Python/k6/Go→Python/job fixtures) и container-functional (свежий Linux owned restart/boot/raw/drain/cleanup). Это проверка точного engineering commit, не научные результаты.

## Открытые границы

Native forced-kill milestone: `TestForcedReplicaTerminationPreservesRouterOutcome` запускает реальный cmd/replica в дочернем процессе с30s demand. До kill подтверждает executing=1 через readonly metrics, затем принудительно завершает только этот owned child. Реальный HTTP-router возвращает502/transport_error, пишет ровно один schema-valid terminal, освобождает reservation. Replica stdout содержит только boot marker; Python `tests.forced_kill_check` получает missing_shutdown и unknown tail, physical_complete/research/H1/H2=false. Windows3повтора и Linux race3повтора прошли; exported actual fixture tmp/native-forced-kill-20261011 проверен Python. Это native process characterization, отдельная проверка Docker kill при нагрузке остаётся. CI schemas job повторяет actual child→Go recorder→Python audit. Новые tests не заменяют admission journal и не ослабляют T15.

Scientific E06b не подтверждён. При принудительном завершении незаписанные physical stages неизвестны, client/router error не заменяет их. До отдельного O08 решения строгий T15 mismatch/loss gate остаётся. Full run/collect, resource isolation, safe repeats/interrupt, manifest/seal и clock accuracy требуют следующих milestones. T14 остаётся In Progress; H1/H2 claims при unknown bound запрещены.
