# T14 — проверка загрузчика и load resolution

10.10.2026. Второй pure Go этап научного runner после planner/registration и functional Compose. [ADR0009](../adr/0009-config-load-resolution.md). T14 остаётся в работе.

Реализация4c5c58e, коррекция прогрева ecc7eb7; [CI38079651528 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38079651528): Go/vet/build/race/consumer, schemas/k6 и container-functional из clean Linux checkout.

## Реализовано

`experiment validate --config path.json|yaml` и `resolve --config … --run-id … --endpoint …` работают без Docker, сети и изменения входов. Loader ограничен1MiB/depth64, сохраняет uint64 seeds, отклоняет duplicate/escaped-duplicate/case/unknown/missing/null keys, YAML anchors/aliases/merges/nonstring keys/multiple documents и nonfinite values. JSON Schema встроена в binary; загрузка внешних schemas запрещена. Policy/workload проверяются существующими routing/replica contracts. Нельзя передать настройки чужого алгоритма через typed Config.

Resolved config явно сохраняет начальную rate и переходы hold/ramp; policy serialization сохраняет нулевые beta/epsilon. Положительные durations представимы в ns; generator stages/event offsets — целые ms, rates — целые requests/s. CLI добавляет30s connection warmup при α=.3, затем оставшийся warmup на начальной rate, сохраняет непрерывный work index, вычисляет проектные measurement offsets и формирует pinned k6 load-plan с drain≥client deadline. Это предварительное преобразование, не registered execution.

## Evidence и команды

- Failing tests до реализации: Go undefined loader/resolver, CLI отклонил validate; Python schema отклонила новые arrival fields. Дополнительный regression test обнаружил скрытые irrelevant typed policy parameters; исправлено. Проверены правильное имя Peak `tau_ms` и roundtrip нулевых coefficients.
- Go tests: strict input/boundaries, actual block YAML с seed2^64−1, semantic guards, политики default/no_age/no_explore, независимые буквальные E02/E03/periodic timelines и warmup0/10/90/180s. Консистентность с methodology выявила и исправила ошибочный однофазный warmup до научных запусков. Общие Windows `go test ./...`, `go vet ./...` и Linux `go test -race ./...` прошли; Python contract/Compose suite16 tests прошла.
- CLI synthetic resolution проверена Python config/load-plan validators. Закреплённый k6v2.3.0 принял output через actual `validatePlan/buildOptions/plannedIterations`; marker `ARR_RESOLVED_FIXTURE passed research_results=false`. Расчёт189000 planned iterations — арифметика fixture300rps×30s+500rps×(60+300)s, нагрузка не запускалась.

Повторить из корня:

```text
go test ./internal/experiment ./cmd/experiment
go run ./cmd/experiment validate --config tests/fixtures/contracts/config-valid.json
go run ./cmd/experiment resolve --config tests/fixtures/contracts/config-valid.json --run-id synthetic_check --endpoint http://router:8080/v1/work
python -m unittest tests.test_contracts tests.test_compose_functional
```

Все fixture C_ref/VU/resources — синтетические, `research_results=false`. До main execution остаются canonical Job→calibrated config (включая initial states E04/E07), frozen provenance/precision checks, реальные barriers/event send+ack, stop/start, interruption/repeats, raw collection/sealing. Вычисленный offset не доказывает точность фактического t0. H2 native absolute error bound неизвестен.
