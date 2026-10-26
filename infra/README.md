# Функциональный контейнерный стенд T14

Этот профиль проверяет ПО и наблюдаемость. Это не scientific run, не calibration/pilot и не замена registered main protocol. Main resolver/run/collect, fault timeline, batch и seal реализованы; незавершённые критерии T14/T15 и scientific gates перечислены в [PROJECT_STATUS](../PROJECT_STATUS.md). Наличие этих компонентов не означает готовности основной серии. Исходное решение functional-профиля — [ADR0008](../docs/adr/0008-functional-compose-stack.md); отдельная калибровка — [calibration plan](../docs/architecture/calibration-plan.md).

Из корня checkout, при работающем Docker engine и Linux/amd64 контейнерах:

```text
python -m pip install -r requirements/schema.lock
python -m scripts.compose_functional
```

Дополнительная проверка real stop/start до traffic: `python -m scripts.compose_functional --control-check`, при наличии host Go1.27.2. Helper назначает explicit loopback admin ports, проверяет ownership/generation/readyz через Go adapter и сохраняет8timeline rows/process diagnostics; затем обычный k6/raw/drain check и cleanup. При ошибке logs/failed rows сохраняются. Никакой H1/H2 precision claim: [ADR0012](../docs/adr/0012-owned-docker-process-control.md), [evidence](../docs/development/t14-docker-verification.md). Linux CI проверяет этот режим.

Нужен Python≥3.10, для повторения CI —3.12.1. Helper собирает Dockerfile, создаёт unique Compose project, ждёт readiness и пять Prometheus targets, запускает3s k6 fixture, проверяет generator/router/physical replica terminal IDs, raw schemas, counters и drain, затем удаляет только свои контейнеры/сеть. Raw/diagnostics сохраняются в `tmp/arr-functional-<id>` даже при ошибке. Default policy DAE; `--policy p2c_peak_ewma` и прочие реализованные IDs выбирают метод; несовместимый variant отвергает Go constructor. `--no-build` допустим только когда локальный functional image соответствует текущим Go исходникам; fresh checkout использует обычный build.

План functional: rate30rps,3s,8 fixed VUs, delay10ms/256bytes,4replicas×4workers/queue64, routing101001/workload1001/fault201001/observation401001. Это **тестовые настройки**, не C_ref или профиль основной серии. Полный resolved Compose JSON и load-plan сохраняются. Один arrival на точной конечной границе может не стартовать: сохраняются planned/actual/dropped, discrepancy не маскируется. Функциональный guard требует actual≥60, no drops, все actual terminals success и строгую physical reconciliation; это не научный throughput criterion.

Пять upstream images закреплены в [images.lock.json](images.lock.json) по проверенным RepoDigests. BuilderGo1.27.2, static nonroot runtime, Prometheus3.15.0, Grafana13.2.3, k6 2.3.0. App rootfs read-only; GOMAXPROCS1/CPU1/memory512MiB — только functional limits, CPU sets/host isolation не откалиброваны. На Linux uid/gid app соответствует непривилегированному пользователю helper, чтобы exclusive0600 trace files были доступны; на Windows bind использует host ACL и uid65532. Никакого host networking, fixed container_name или global prune.

Для проверки UI:

```text
python -m scripts.compose_functional --keep
python -m scripts.compose_functional --cleanup tmp/arr-functional-<id>
```

`--keep` оставляет только работающие Prometheus/Grafana, Go apps уже drained/stopped. Откройте URL grafana из последней строки и dashboard `/d/arr-diagnostics`. Anonymous Viewer на loopback; порты динамические, наружу не публикуются. API import проверяется helper; visual rendering отдельно. Cleanup проверяет owner record и labels. Остановленный oneoff generator удаляется отдельно по проверенному ID до Compose down; неизвестный service прерывает cleanup без мутаций. App/raw bind не удаляется. Без keep cleanup автоматический.

`functional-report.json` содержит counts и unverified precision; `ui_rendering=pending` не выдаётся за rendering pass. Отдельный `ui-verification.json` и screenshots могут фиксировать manual/browser review без перезаписи raw. Native error bound неизвестен; H2 eligible=false. Manifest/checksum seal и backup — T15. Научные выводы из этого профиля запрещены.
