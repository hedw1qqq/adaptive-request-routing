# ADR0057 — bounded API inspection в периодических collectors

Принято24.10.2026, scoped senior-architect plan. Отдельная ветка codex/t16-collector-api-inspection от67f9ddb; PR31 принимается независимо. Production requests/policies/protocol2 endpoints не меняются.

## Основание и цель

Два local Compose controls завершились invalid. Actual retained HTTP200 body прошёл production decoder; after-inspection отсутствует. Отдельные8paired samples info+inspect:CLI median553744323.5ns, API17035924ns. Это основание уменьшить control-plane overhead, но не доказанная причина всех failures и не обещание performance improvement алгоритмов. Raw и ограничения — [verification](../development/t16-monotonic-runner-verification.md).

Контракт API проверен по [официальной v1.51 reference](https://docs.docker.com/reference/api/engine/version/v1.51/) и [OpenAPI specification](https://docs.docker.com/reference/api/engine/version/v1.51.yaml), SHA f51b797750a7f64334e529e3ecaf3a28d0c531c07b54edeed06007c18bb605eb; local copy functional/collector-api-spec-20261024. Versioned GET /info и /containers/{id}/json; response open schema: лишние поля игнорируются, используемые обязательные поля проверяются строго. Не выводить unversioned API из версии клиента.

## Решение и границы

1. Переиспользовать existing engineStatsClient local unix/npipe dialer, API negotiation1.44–1.51, bound daemon ID и endpoint. Bootstrap сохраняет CLI verifyDaemon до/после API handshake. Затем collector читает **тот же захваченный endpoint**, не следует изменениям Docker context. GET /info до/после подтверждает daemon ID. Mutations/owner/preflight/teardown остаются CLI с прежними проверками context/daemon; retry/fallback нет.
2. Разрешить private client GET /containers/{registered64hexID}/json только для constructor-owned target IDs. Bounded64KiB response,5s deadlines, redirects/compression/remote endpoints запрещены. Project/service/run/role/image/restart/generation/admin-bindings проверки прежние. Полный inspect body (может содержать Env/clock secret) **никогда не сохранять и не выводить**: извлекать только прежний dockerInspection whitelist.
3. engineStatsClient.snapshot и периодические app runtime probes используют этот inspector; before/after source и атомарные owned stop/start/generator transition guards сохраняются. Общая fetch logic допускает test injection inspector; прежний CLI factory нужен для existing focused tests, production factory явно выбирает API, fallback при ошибке запрещён. API client/HTTP transports закрываются с join существующих samplers.
4. В runtime/engine collection metadata добавить совместимую optional **полную группу** inspection_transport=pinned_local_engine_api_v1, inspection_api и inspection_endpoint_sha256. Новая production запись содержит все3; старые records без группы читаются как legacy. Python rejects partial/unknown группы, проверяет одинаковую API/endpoint identity обоих collectors и endpoint/API engine sample binding. Labels/Env/произвольные inspect поля в артефакты не добавляются.

## Риски и проверки

Pinned endpoint может перестать обслуживаться или сменить daemon: connection/identity failure остаётся terminal, не fallback к новой context. Snapshot generation/port mismatches остаются FAIL; неизвестные ресурсы не превращаются в нули. Смена транспорта сама по себе не закрывает resource coverage/isolation/precision или observer overhead gate.

Implementation checklist:

- Strict whitelist decoder + missing/null/type/foreign ID/label/image/restart/port/generation/oversize/duplicate tests; Env/token не попадает в projection/error.
- Fake local HTTP tests before/after inspection, /info identity change, no CLI calls после bootstrap, registered-only paths, cancellation и zero retries; runtime owned transitions по прежнему коду.
- Go/race и independent Python optional-metadata/legacy negatives; actual owned normal/SIGINT/fault source runs, retained raw/count/drop/cleanup checks. Не повторять до PASS; сохранить failed attempts.
- Измерить **фактический** collector duration/gap/skip до/после на отдельных bounded probes; не смешивать functional CPU0 runs с calibrated algorithm comparison. Обновить status/handoff, не повышать scientific flags.
