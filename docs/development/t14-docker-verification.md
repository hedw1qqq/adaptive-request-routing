# T14 — owned Docker ProcessControl

10.10.2026. [ADR0012](../adr/0012-owned-docker-process-control.md). Production adapter `internal/experiment.OwnedDocker` реализует ProcessControl существующего Controller; полный scientific runner ещё не завершён.

## Реализация и проверка

Constructor копирует bindings до IO и readonly проверяет local context endpoint/daemon ID, full container IDs, project/service/run/replica-role/oneoff labels, image identity, restart=no, running state и loopback admin mapping. Stop/Start проверяют состояние и ownership до/после одной CLI command; изменившийся ID/daemon/порт, повторное действие или неподтверждённое состояние отклоняются. Parallel targets разрешены, overlapping operation одного target отвергается. Start получает новый StartedAt; readyz проверяется отдельно. Snapshot содержит whitelisted diagnostics, не Env/полный inspect. CLI stderr не попадает в errors.

Native executable запускается без shell, с fixed --context, deadlines, WaitDelay и caps64KiB/16KiB. Реальный helper-child test сначала обнаружил обход Write-limit через promoted bytes.Buffer.ReadFrom; embedding заменён named buffer. После исправления stdout/stderr overflow действительно отменяет child и возвращает ErrDockerOutput. Timeout убивает CLI, но не доказывает отмену daemon action; failed control event имеет unknown actual bounds.

Unit tests: foreign/run/service/role/oneoff/image/admin identity, state/restart policy, daemon/context drift, immutable input copy, strict missing/duplicate/null/case/shadow/UTF8 output, canceled/failed/post-mutation inconsistency, same-boot/changed-port rejection, no replay, concurrency, native subprocess limits/cancellation/stderr secrecy. Focused suite прошёл3повтора; Windows all-Go/test/vet/build, Linux WSL all-Go race и Python19unittest прошли. Owner environment сохраняет только consumed allowlist; произвольные ARR_* и private Docker environment не копируются в artifact.

## Реальный функциональный стенд

`python -m scripts.compose_functional --control-check` требует pinned host Go и Linux Docker; CI container-functional использует тот же путь. Первый anonymous-port вариант не прошёл ownership confirmation после Start; failed данные не объявлены успешными. Исправленный control-check выбирает четыре loopback ports, удерживает host sockets через build и освобождает непосредственно перед Docker up; explicit bindings должны переживать restart. Bind race приводит к failed fixture, а не переназначению target.

Успешный Windows/desktop-linux fixture `arr-functional-81048c980ddf`:

- Real initial state ACK на всех4replicas, state degradation/recovery, физический stop/start replica4:8schema-valid timeline rows.
- До/после тот же full container ID, новая StartedAt, observed exited→running и отдельный HTTP readiness. `control-process-report.json` и `control-timeline.jsonl` проверены Python; flags research_results/h1_eligible/h2_eligible=false.
- После control без in-flight workload выполнен прежний короткий k6/raw/counter/Prometheus/Grafana/drain check; functional_pass=true. Собственные containers/network удалены, точные project filters пусты; ignored artifacts сохранены.
- Failed `arr-functional-6e9d3b4deb37` и `arr-functional-74c87ce7de5e` сохранены как failures, их ресурсы удалены. Diagnostic persistence исправлена: failed command row записывается до дополнительного snapshot. Это не pilot/confirmatory runs.

## Открытые gates

Hosted [CI38084514672](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38084514672) для commit b0f74cc завершился success во всех трёх jobs: go, schemas и container-functional. Последний запускает свежий Linux Compose fixture с `--control-check`, включая реальные stop/start, generation/readiness и последующий k6/raw/metrics/drain/cleanup; текущая форма control report со schema/protocol проверена. Это functional evidence, не исследовательские данные.

CLI intervals включают ownership/pre/post checks и не подтверждают H1≤10ms. Anchor uncertainty в fixture неизвестна; H2 native bound не установлен. Generation marker не заменяет raw boot correlation: restart был до traffic, active kill completeness/O08 пока не проверены. Actual producer anchor, warmup/barrier/run/collect, resources, repeats/interruption и T15 seal обязательны. T14/AC08/AC10 не закрыты.

11.10.2026: CI38127247363 container-functional failed, Go/schemas (включая native forced-kill) passed. Local failures сохранены: arr-functional-10029bd058a5 — preflight CLI exceeded2s до dispatch; arr-functional-d8fe72a780c9 — составной Stop exceeded5s после перехода individual commands на5s. По уточнению ADR0012 разделены HTTP budget(≤5s) и optional ProcessTimeout(≤60s,0 сохраняет прежний Timeout). Functional fixture: CLI5s/process40s/overall120s, без retry; actual bounds сохраняют всю задержку safety checks. Дополнительные command/process budget fields добавлены в новый control report. Local arr-functional-263ec6585e55 с новым process budget прошёл stop/start/readiness и89raw/counter/drain checks, cleanup пуст; его report был скомпилирован до добавления новых budget fields, проверку этой формы выполняет следующий CI. Все три owned projects удалены; failed artifacts не объявлены success. Deadline/default/parent-cancel/config negatives и Linux race проходят. Это correctness budgets, не настройка scientific timing gate; H1/H2 precision не подтверждены.

## Ревью 11.10.2026: неожиданная смена поколения процесса

Коррекция budgets проверена в fresh Linux Compose arr-functional-8cffdd37866e: [CI38128479741](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38128479741), exact commit780717992d291f1999aec9ae08aad697678133fa, все3jobs SUCCESS. Python потребитель проверил новую форму control report с command_timeout_ns=5000000000/process_timeout_ns=40000000000; stop/start/readiness, raw reconciliation и cleanup прошли. Это закрывает проверку новой формы report, оставленную открытой в предыдущем local fixture; scientific precision gates этим не закрыты.

Ревью диапазона `6dc762a..bc9140e` обнаружило пропуск в OwnedDocker.Snapshot: identity/image/port проверялись, но внешняя смена StartedAt могла остаться незамеченной. Snapshot и pre-mutation checks теперь требуют закреплённого поколения; только успешно подтверждённый owned Start атомарно принимает новое. Nonzero RestartCount отвергается в профиле restart:no. Snapshot во время Start может безопасно вернуть ошибку до принятия нового поколения; atomic.Value защищает concurrent read/write. Sole control ownership остаётся обязательным: отдельные CLI checks не доказывают отсутствие внешних действий между ними.

[PR#30](https://github.com/hedw1qqq/adaptive-request-routing/pull/30), head9265103, проверен и слит merge93e7427. Focused Windows tests/vet и Linux race3повтора прошли; [CI38086362071](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38086362071) SUCCESS во всех3jobs, включая real Compose stop/start/readiness. Regression tests проверяют foreign generation/restart history без mutations; прежний Stop/Start test подтверждает Snapshot нового разрешённого boot. Это не закрывает O08 raw correlation/active-kill completeness и не подтверждает scientific E06b.
