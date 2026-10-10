# T14 — функциональный Compose и Grafana

10.10.2026. Следующий bounded шаг после pure planner/registration по [ADR0008](../adr/0008-functional-compose-stack.md). Основной runtime runner ещё не готов, T14 остаётся открыт.

## Фактические проверки

Официальные образы реально pulled, их RepoDigests/amd64 проверены и закреплены в infra/images.lock.json. Dockerfile собирает существующие Go router/replica; app runs nonroot с read-only rootfs. Python functional helper не заменяет проектируемый Go experiment runner и не подтверждает scientific resolved configs.

DAE functional project `arr-functional-8afbe1070c3a`:89 actual client terminals,89 router и89 physical replica terminals, no drops/duplicates, все4replicas посещены, zero raw write/drop losses, exit0 после SIGTERM drain. Generator planned90; одна конечная arrival не стартовала — исходные counters сохранены. Strict validation прошли client/router/replica/policy-trace/health/load-plan/summary. Это counts проверки ПО, **не измерение научной эффективности**. Root ignored `tmp/arr-functional-8afbe1070c3a`, research_results=false.

Prometheus пять targets UP и success counter89; Grafana import API вернул11 panels. В actual browser проверены все headings/series legends, графики загрузились, datasource errors не видны. Скриншоты `grafana-ui.png`, `grafana-ui-lower.png` и отдельный ui-verification.json с hashes сохранены в том же root. Dashboard spans/histogram p99 — только diagnostics, не final client percentiles. UI ephemeral URL закрыт, контейнеры остановлены/удалены после проверки; artifacts сохранены.

Проверка cleanup обнаружила оставшийся stopped oneoff generator: Compose down сам его не удалял. Новый failing regression test воспроизвёл отсутствие удаления; cleanup теперь после project/service label checks удаляет его exact ID до down. Повторная actual cleanup удалила container/network текущего project, посторонний searxng остался работающим. Unknown service/foreign labels reject до мутаций. Файлы raw не удалялись.

После исправления отдельный Peak functional project `arr-functional-8b71dfa879af` прошёл тот же helper с автоматической полной cleanup. Он проверяет actual Docker+HTTP+k6 цепочку для сильного baseline; scientific сравнение с DAE не выполнялось. Native absolute bound остаётся неизвестным, H2 eligible=false.

Unit suite включает5 helper tests: ownership/unknown oneoff, очистка stopped generator, hidden k6 exceptions/missing summary, terminal duplicates/loss/outcome/replica mismatch. Вместе со schema suite15 Python tests. Commit0df607d, [CI38077805473 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38077805473): Go tests/vet/race/build/external consumer, Python/schema+k6, новый container-functional job. Последний повторил bounded fixture из clean checkout на Ubuntu24.04, включая Linux bind uid и полную cleanup. Это fresh-host functional evidence, не независимое воспроизведение научных результатов T25.

## Оставшаяся T14

Strict YAML/config resolution и default-only policy mapping; registered stages/ramp/jump и actual αC_ref; common warmup/measurement/drain timeline, fault send/ack≤10ms evidence, process-down/restart, resource isolation/cgroup/throttling collection, interruption/repeat/new run_id/two-invalid-stop, научный ingestion/validate/run/collect. T15 seal/backup и T16 precision/calibration/pilot не выполнены. Functional stack не означает прохождение AC08–AC10 в полном объёме.
