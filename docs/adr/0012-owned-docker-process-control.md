# ADR 0012 — owned Docker stop/start

10.10.2026. Принято после scoped senior-architect review для следующего runtime T14 milestone. Не меняет policy/public/admin v1 или protocol2; полный collector/boot accounting остаётся отдельной частью T14/T15.

## Контекст и выбор

Controller из ADR0011 требует ProcessControl с подтверждением фактического состояния. Используем установленный Docker CLI через Go os/exec без shell и новых SDK-зависимостей. HTTP Engine API потребовал бы отдельного Windows named-pipe transport; Docker CLI уже работает на Windows и Linux CI. Управление ограничено локальным daemon context, полными IDs и собственными свежими Compose projects. Не использовать service names как mutation targets, implicit recreate, restart policies, retries или глобальную очистку.

Проверены local CLI help/context/info и официальные [stop](https://docs.docker.com/reference/cli/docker/container/stop/), [start](https://docs.docker.com/reference/cli/docker/container/start/), [inspect](https://docs.docker.com/reference/cli/docker/container/inspect/). Stop явно использует `--timeout 0`: SIGTERM без grace, затем принудительное завершение при необходимости. Это process-down injection, не обычный graceful shutdown/cleanup. Cleanup продолжает применять свой drain. Start запускает существующий остановленный контейнер, не создаёт новый.

## Границы и контракты

- `NewOwnedDocker(ctx, DockerOptions{Context,Project,RunID,Bindings,CommandTimeout})`; binding содержит Target, Service, ContainerID, AdminOrigin, AdminPort. Конструктор readonly: фиксирует context endpoint и daemon ID, проверяет все bindings. Только local unix/npipe endpoint, project `arr-run|functional-<12hex>`, unique targets/services/full64hex IDs, loopback admin origin, valid timeout≤5s.
- Compose app labels `io.arr.run-id`; replica additionally `io.arr.role=replica`. Проверяются project/service/oneoff=false/run_id/role, running/not paused/not restarting, restart policy=no и immutable image ID. Перепутанный router, чужой run/project, oneoff, recreated ID или потерянный target отклоняются до mutation.
- `Snapshot(ctx,target)` возвращает только whitelisted identity/state/admin binding/StartedAt/FinishedAt/RestartCount/image fields. Никаких Env, полного inspect или stderr payload в errors/artifacts. IDs/labels не передаются policy.
- Stop/Start: запрет перекрывающихся операций одного target, проверка context endpoint+daemon ID и ownership/state перед командой, одна command по full ID, повторная readonly проверка после. Stop успех только exited/nonrunning; Start только running/not paused/not restarting с новой StartedAt и прежним admin origin. Повтор Stop stopped или Start running отклоняется, не получает ложный application interval. Targets разных replicas могут работать параллельно.
- Нельзя автоматически перепривязать admin origin после restart: если dynamic published port сменился, run invalid. Будущий scientific Compose должен обеспечивать стабильные порты; short fixture проверяет фактическое поведение установленного daemon. Start ACK не заменяет отдельный readyz и router health recovery.
- Owned executable absolute path, fixed `--context` для каждого CLI invocation, per-command deadline с parent context, output cap64KiB stdout/16KiB stderr, WaitDelay и cancellation. Overflow отменяет CLI. Убийство CLI/timeout не доказывает отмену daemon operation: Controller сохраняет failed/unknown application, не invents rollback. Ошибки typed/coarse без secret-bearing CLI output.

## Raw/state после restart

Replica offsets относятся к собственному процессу; StartedAt — наблюдаемый daemon generation marker, не синхронизированный measurement anchor. В этом milestone capture до/после restart и отдельная readiness подтверждают новый процесс. Никакие offsets разных boot не склеиваются. До научного E06b/collector отдельный ADR разрешит O08: boot correlation, cut logs, restart counter resets и оборванные физические requests. Функциональный stop/start проводится **до** нагрузки, поэтому не используется для проверки completeness активных kill events.

## План и проверка

1. Failing unit tests: identity/labels/admin mapping, command order/full-ID targeting, state mismatches, daemon/context drift до/после, no replay, canceled/overflow/malformed output, per-target concurrency и changed StartedAt/port.
2. Реализовать readonly constructor/snapshot и bounded CLI executor; затем ProcessControl. Существующий Controller даёт host send/verified-return bounds; CLI overhead сохраняется, precision gate не закрывается.
3. Добавить run/role labels в functional Compose и opt-in `--control-check` существующего verifier. Go live test принимает только synthetic owned binding, применяет initial ACK/state events и real stop/start без workload, сохраняет timeline/snapshots; проверяет отдельный readyz. Затем прежний k6/raw/Prometheus/Grafana/drain check и owned cleanup.
4. Go focused/general/race/vet/build, strict Python timeline validation и Linux CI с pinned Go в container job; docs/Issue/Project evidence, T14 остаётся In Progress.

Риски: CLI adds uncertain latency; context retargeting/foreign identities are rejected; post-dispatch timeout has unknown application; dynamic port change invalidates binding. Snapshot и timeline сами по себе не подтверждают H1 clock precision или H2 absolute error. Полный run/collect/resources/repeats и O08 всё ещё обязательны.

Реализация: [проверка](../development/t14-docker-verification.md). Control-check удерживает четыре host sockets через build и освобождает перед up для explicit stable admin ports; bind race — ошибка. Failed timeline row сохраняется до дополнительного snapshot. Native bounded-output tests используют реальный child process, не только fake invoke.

## Уточнение бюджетов 11.10.2026

CI и локальный повтор подтвердили два distinct timeout: один CLI preflight>2s; затем полный Stop>5s при успешных individual commands. Snapshot до/после включает context/daemon/inspect; вместе с единственной mutation это семь последовательных CLI invocations. Предел одного HTTP admin запроса не является корректным бюджетом всей этой операции.

Добавить internal ControlOptions.ProcessTimeout: optional0 сохраняет Timeout как прежний общий бюджет; положительный предел≤60s применяется только ProcessControl.Stop/Start. Timeout для HTTP остаётся(0,5s], command timeout OwnedDocker —(0,5s]. Нельзя задать ProcessTimeout без ProcessControl. Outer parent cancellation ограничивает любой бюджет; post-timeout application остаётся unknown. Ни checks, ни no-retry contract не ослабляются. Unit validation/aggregate-deadline/cancel tests до реализации.

Functional fixture: individual CLI5s, process aggregate40s покрывает семь вызовов с максимумом35s; live fixture overall120s, Python child limit150s. Это fixed correctness budgets, не результаты calibration/precision. Scientific runner сохраняет эффективные бюджеты и actual intervals в config/artifacts; H1 uncertainty gate неизменен. Частичные artifacts при failure остаются invalid; никаких повторов mutation внутри adapter.
