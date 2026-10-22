# ADR0050 — zero-rate executor tail внутри drain budget

Принято22.10.2026. T16 выявила generator accounting failure до main. Это исправление общего LoadPlan→k6 runtime mapping; policies, primary hypotheses/windows, schema1/protocol2 и допуск generator gap≤1 не изменяются. Scoped plan по senior-architect, без fork k6/нового сервиса.

## Evidence и механизм

Fast endpoint1ns/3000rps/512VU/10+20s: quota2CPU дала P90000/A87682/D2051, residual267; quota4CPU — P90000/A89987/D0, residual13. Оба datasets сохранены quality_verified=false. Physical streams closed; это не недостающие replica events, и residual не называется измеренным dropped_iteration.

Первичный источник — pinned k6 commit e0887846143ab176d4b5483c9d52cf3b3e009f1a: [ramping_arrival_rate.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/executor/ramping_arrival_rate.go), [helpers.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/executor/helpers.go). Exact fetched executor SHA1789c70c85e03a8790c71c397d6be5af6f6316185650554e159790393bde7947. Run создаёт duration contexts/startTime на L338, активирует preallocated VUs на L440 и берёт отдельный emission start=time.Now на L450. Проверки regDurationDone на L458/469 завершают loop раньше, чем обязательно будут посещены все integral crossings; dropped counter увеличивается только после TryRunIteration=false. Это допускает residual при startup/scheduling lag. Наблюдения согласуются с механизмом, но residual/rate не объявляется измеренной длительностью activation.

## Решение

Logical LoadPlan описывает только arrivals: duration T, intensity λ(t), integral P, client deadline C и общий drain D. `buildOptions` вычисляет G=min(1000ms,D−C). При G>0 runtime stages получают instant step к rate0 (duration0) и zero-rate hold G; k6 gracefulStop становится D−G. При G=0 mapping сохраняет прежнюю форму. Переданные logical stages не мутируются.

Положительная площадь/число arrivals не добавляются; итоговый deadline budget T+G+(D−G)=T+D. Runtime gracefulStop≥C. При startup+dispatch lateness<G executor может посетить последние logical slots до regDurationDone. Это не гарантия capacity: drops, residual>1, parent cancellation и незакрытые terminals по-прежнему invalid. Tight legacy envelopes без slack не получают скрытого увеличения бюджета и не объявляются qualified.

Фактическая отправка последнего logical slot может оказаться после logical measurement end, в пределах drain. Её timestamp не сдвигается: global A/C включает её, send-cohort [start,end) — нет. Сохранять phase counts/actual rate и planned demand раздельно; не подменять integral actual sends. Source producer origin/phase barriers не меняются и не становятся independent accuracy proof. Все methods используют общий mapping; historical raw сохраняет прежний captured load source/version.

## Validation и приёмка

- Pure JS: logical stage prefix/area/P неизменны, zero tail не добавляет visits, deadline identity, graceful≥client, slack0/partial/full, no input mutation и ramp/step cases. Модель с startup lag показывает старый cutoff и bounded новый запас; это calculation fixture, не измерение clock accuracy.
- Node и pinned k6 selftest, existing real k6 contract checks, Go resolver→generator/clock/phase и owned Compose suite. Не менять Go schemas/config phases/rate formulas ради mapping.
- Реальный тот же fast3000rps/512VU/quota4 probe с сохранением failed predecessors. При D0 и residual≤1 проверить actual clock/cohort/raw/settings/observer cleanup; если нет — diagnose, не расширять tolerance. Затем дальнейшая T16 qualification, а не объявление main/H1–H3 готовыми.

Source/precision/isolation/headroom/freeze flags остаются самостоятельными. Один исправленный probe не устанавливает final C_ref или final generator headroom.

## Фактическая проверка22.10

Два новых quota4 probes с guard дали P=A=90000,D0, то есть исходный residual не повторился. Однако оба завершились exit110/C89999 из-за backward client clock; это **invalid**, а не successful headroom qualification. Во втором failure-only error diagnostic сохранил точные Unix before/after/origin и work_index, delta−1ms. Diagnostic не ARR_EVENT/terminal; source clock и исходы не исправляются. Профиль остановлен после двух последовательных invalid; все четыре attempts/raw/hashes/cleanup и отдельная короткая clock-only диагностика сохранены. [T16 evidence](../development/t16-calibration.md) отделяет исправление cutoff от открытого clock/precision gate.
