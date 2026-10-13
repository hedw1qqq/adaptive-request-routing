# T13 — observer backpressure и planned accounting

13.10.2026. Bounded functional fixture; исследовательский protocol2, load generator и summary schema не меняются.

CI38278259778/4dbb078: Go/container-functional success, schemas failure в существующей backpressure fixture на `abs(planned-actual-dropped)<=1`. В runtime commit отсутствовали изменения load/generator. Падение воспроизведено локально с pinned k6v2.3.0: `planned=1200`, `actual=49`, `dropped=1149`, разница2. Raw сохранён в `tmp/t13-synthetic_test_fixture-cn64ew7z`; это функциональные данные, не main/pilot series.

Проверен [закреплённый executor k6v2.3.0](https://github.com/grafana/k6/blob/v2.3.0/lib/executor/ramping_arrival_rate.go): цикл возвращается по regDurationDone до TryRunIteration/регистрации dropped; dropped выдаётся, когда нет свободного VU. Следовательно, integral planned не гарантирует универсальный предел одного незарегистрированного arrival при намеренно остановленном stdout consumer. Это объясняет несостоятельность test invariant; конкретную временную трассу двух пропущенных arrivals источник сам по себе не доказывает.

Исправлен только functional harness: обычные случаи сохраняют строгий предел±1. Intentional backpressure проверяет отсутствие excess observed counts и все прежние physical/client/summary/schema/uniqueness invariants, сохраняет exact `unaccounted_planned`, не увеличивает dropped и не присваивает scientific eligibility. `arrival-accounting.json` имеет kind functional_generator_arrival_accounting и research_results=false; raw/parsed summary сохраняются даже при последующем assertion failure. Scientific exclusion rules/T15 остаются отдельным неготовым gate, не ослабляются этим тестом.

Три unit-пробы RED→GREEN: gap2 при backpressure сохраняется без изменения counters; тот же gap2 в обычной fixture отвергается; excess actual+dropped над planned при backpressure отвергается. Повтор полного bounded harness прошёл9cases, сохранив собственный gap1 в backpressure (50actual/1149drops). Это verification исправленного harness, не отбор экспериментального результата: первая failed gap2 попытка не удалялась.

Local Linux harness выполнялся без schema-validation из-за отдельного Python environment. Его raw независимо проверен pinned Windows Python:223events первой failed fixture и225events verification fixture, load/client/summary schemas и raw→parsed равенство прошли. Hosted CI с установленными schema dependencies остаётся отдельной проверкой этой ревизии; старый failed run не переименовывать в success.
