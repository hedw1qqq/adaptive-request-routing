# T14 — owned Docker producer: lifecycle и stream

11.10.2026. Реализован `StartDockerProducer` по [ADR0018](../adr/0018-owned-docker-producer.md). Это prerequisite общего Compose runner, не завершение T14/T15 и не эксперимент по H1–H3.

Adapter принимает fresh created generator/full ID, explicit local context/project/run/image и bounded callbacks/writers. Проверяет daemon, labels, generation, отсутствие restart history/TTY/autoremove/log rotation и canonical k6 command с explicit config. Created observation сохраняется до единственного Start; после него сохраняется StartedAt. `logs --follow` читает retained startup bytes. Успех требует schema/run/order/count gates, summary и independently inspected exit0 того же процесса. Wait timeout только наблюдает. Close/parent cancel joins read CLI и отдельно проверяет/останавливает owned container. Неопределённый Start reply тоже требует проверки возможного побочного эффекта. Cleanup имеет независимый deadline30s; daemon/ownership/generation mismatch запрещает stop. Container deletion принадлежит creator.

## Проверки

RED: API/types отсутствовали; focused tests не компилировались. GREEN: fresh identity/command/image/TTY/rotation/reused-state, missing/null inspection, initial/post-start RecordState failures, raw/record/parse/budget/stderr failures, missing summary, nonzero exit, premature EOF, observer timeout, parent/Close cancel, generation/daemon swap и uncertain Start dispatch. Отдельно проверено, что успешный reply Stop без actual exited не считается cleanup proof. Fake Docker заменяет только внешний CLI boundary, parsing/lifecycle остаются настоящими.

Реальный Docker Desktop local context `desktop-linux`, server28.3.2; pinned k6 reference берётся из `infra/images.lock.json`. Каждый режим создаёт отдельный fresh read-only container с CPU1/memory512MiB/pids128, network=none, без privileges/socket/host network. Endpoint127.0.0.1:1 внутри контейнера намеренно недоступен: actual failed HTTP attempts проверяют stream, не router performance. Completion:89clients/1summary/exit0. Cancellation:10clients/0summary/verified exited, retained partial raw. Оба full container IDs после joined adapter были independently inspected и удалены без force/prune; по их project labels ресурсов не осталось.

Raw root `tmp/docker-producer-20261011` исключён из Git. Python audit сверил каждый raw observation с `records.jsonl`, проверил schemas/run/request identities/counts, created→running→exited и стабильные daemon/generation/image labels. Все научные flags=false; clock_probes=[] явно passive, не допускается в RunProducerEvents как owned clock binding.

Локально прошли Windows `go test ./...`, `go vet ./...`, `go build ./...`, Python26unit tests и Linux all-Go race. Дополнительные storage/stop-verification tests прошли focused checks. CI добавляет real Docker fixture под race и независимый Python audit; hosted result фиксируется после завершения по точному commit.

## 26.10 — отдельный бюджет создания тестового контейнера

Merge CI40383914825 на29ff804: go/schemas PASS, container-functional FAIL в TestDockerProducerLive/complete на `container create` после5s, до начала producer traffic. Точная причина задержки daemon неизвестна; исходный failed log сохранён в `tmp/main-merge-ci-40383914825.log`. PR37 на точном e7f10bd ранее прошёл все3jobs; эти результаты не заменяют failed merge check.

Scoped fix касается только fixture: копия setup owner даёт create-команде30s внутри прежнего общего120s deadline. Producer CommandTimeout и остальные control/ownership проверки остаются5s; production code, workloads и научные критерии не изменены. Нет retry, force/prune или удаления unknown targets.

Локальный actual `go test -race ./internal/experiment -run '^TestDockerProducerLive$' -count=1 -v` PASS: complete89clients/1summary, cancel13clients/0summary. Fresh `tests.docker_producer_check` подтвердил raw/ownership/lifecycle, контейнеры удалены. Артефакты в `experiment-data/functional/docker-producer-create-budget-20261026`, hashes в catalog131files из [equal-direct evidence](t16-equal-direct-verification.md). Это functional verification, не исследовательский результат. Hosted CI исправленного commit проверяется отдельно.

## Воспроизведение

Предварительно pull pinned k6 reference из lock. Из корня checkout с доступным local Docker daemon и Python dependencies:

```text
ARR_DOCKER_PRODUCER_FIXTURE_DIR=<absolute new output root>
go test -race ./internal/experiment -run DockerProducerLive -count=1 -v
python -m tests.docker_producer_check --input <output root>
```

На PowerShell использовать `$env:ARR_DOCKER_PRODUCER_FIXTURE_DIR=...`; Windows без race toolchain может выполнить обычный test, Linux race обязателен в CI. Повтор использует новый root; существующие complete/cancel directories не перезаписываются. Test не делает pull автоматически и не удаляет неизвестный/running container при failed cleanup. Отсутствие env явно skips actual fixture, не подтверждает её прохождение.

Следующий стык: private network clock receiver и три owned setup probes, creator/provenance/resources, общий run/collect/repeats/interruption, O08 и T15 seal. Docker buffering/CLI overhead и diagnostic UTC не подтверждают accuracy; passive anchor не заменяет научный timing gate.
