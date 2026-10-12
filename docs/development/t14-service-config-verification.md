# T14 — исполнение resolved config сервисами

12.10.2026. [ADR0020](../adr/0020-service-config-projection.md), [план](../architecture/service-config-plan.md). Functional fixture; исследовательские результаты отсутствуют.

## Реализованная граница

Pure Config.RouterStartup/ReplicaStartup сохраняют explicit policy/workload/health/seeds/observation и canonical config SHA256. Router/replica `--config` отвергают смешанные experiment flags, требуют явные identities и router raw paths. Параметры поступают в существующие constructors, без ConfigFor defaults. Initial states применяет Controller, не сервис. GOMAXPROCS явно применяется до worker/health startup; cpu/memory enforcement остаётся будущему creator.

Запись ARR_SERVICE_CONFIG в stderr отражает projection и actual GOMAXPROCS; ошибка/short write прерывает startup. Stdout raw contracts не меняются. Конфигурационный HTTP write budget=router deadline+1s; default deadline2s сохраняет3s. Health loader/Python теперь оба запрещают timeout>=interval, как health.New.

## Проверки и фактические данные

Pure tests: отличающиеся от defaults durations/limits/seeds, max uint64, zeros и все12policy/variant pairs, hash/alias isolation, invalid run/foreign replica, health equality. Command tests: overrides и missing identity/paths до artifacts, GOMAXPROCS restoration, diagnostic writer failure. ServePair real HTTP test отличает10ms и300ms write budgets для60ms handler.

Локальная actual CLI fixture: Linux binaries собраны с `-race`, владелец процессов тоже выполнялся с `go test -race`. `tmp/service-config-race-20261012`: N2, DAE tau113/919ms, prior7ms, beta.8, epsilon0, workload17ms, payload73bytes, workers2/queue0, observation seed=uint64 max/fraction1. Ambient GOMAXPROCS9 заменён config router1/replica2. Независимый Python audit прошёл.

33success logical events/33pair traces;34physical terminals, включая один direct request до Initialize. Этот запрос зафиксировал multiplier1; после actual ACK первая replica использовала initial multiplier2. Затем обе replica получили multiplier190: последний запрос с3.23s заданной работой завершился HTTP200 при deadline4.01s/client4.5s. Это regression check transport budget, а не измерение algorithm performance. Raw boot/shutdown counts проверены; SIGTERM/Wait завершены до сохранения итогового proof. Initial timeline outcome=`applied` по действующему contract.

Предварительная `tmp/service-config-final-20261012` прошла с обычными binaries; её не обозначать race-проверкой сервисов. Ещё более ранняя `tmp/service-config-20261012` завершилась ошибкой fixture (GET вместо PUT/readiness существующего API); failed raw сохранён отдельно, не выдан за passing data. Cleanup ordering исправлен: сначала join children, затем cancel parent.

Команды повторения на Linux из checkout:

```sh
go build -race -o /tmp/arr-service-router ./cmd/router
go build -race -o /tmp/arr-service-replica ./cmd/replica
ARR_ROUTER_BINARY=/tmp/arr-service-router ARR_REPLICA_BINARY=/tmp/arr-service-replica ARR_SERVICE_CONFIG_FIXTURE_DIR=/tmp/arr-service-fixture-new go test -race ./internal/experiment -run ServiceConfigLive -count=1 -v
python -m tests.service_config_check --input /tmp/arr-service-fixture-new
```

Использовать новый отсутствующий output directory; установлен Python из requirements/schema.lock. В CI добавлена эта же цепочка. Hosted результат фиксируется по конкретному commit/run после завершения workflow, не по наличию stage в YAML.

## Ограничения

CI38237625850 (933d46f) завершилась schemas failure: первая replica не распознана ready за45s, child killed по parent deadline. Container-functional/Go прошли, включая actual settings/readiness. Root cause подтверждён RED test: exec pipe объединяет/дробит writes, а fixture читала readiness только по prefix отдельного chunk. Исправлено incremental newline framing с линейным scan и bounded сохранением stdout/stderr. Coalesced/fragmented cases GREEN; actual Linux race fixture `tmp/service-framing-20261012`8.38s, независимый Python33logical+1direct audit прошёл. Budgets и service behavior не ослаблялись; failed CI не скрыта и не переименована в success.

Fresh whole-diff reviewer нашёл два P2: data URL aliases с/без `/` отклонялись поздно после raw files; replica ID с `=` невозможно передать mandatory admin flag. Оба воспроизведены failing pure/CLI tests, исправлены bounded startup validation и прошли повторную проверку. В service membership `=` запрещён; normalized URL uniqueness проверяется без изменения сохранённого config/hash.

Общие локальные проверки прошли: Windows `go vet ./...`, `go test ./...`, `go build ./...`; Linux `go test -race ./...` и внешний `tests/consumer` с race; Python unittest27tests. Новая compiled fixture дополнительно прошла с race-instrumented router и replicas.

Startup diagnostic не manifest/seal и не доказательство cpu/memory limits; factory hash относится к normalized JSON, не исходному YAML. Fixture purpose=functional; research/resource/H1/H2 flags=false. Полный Compose creator, resources/measurement-window/active-fault/collection/repeats и T15 остаются открыты. T14 In Progress.
