# ADR0065 — тестовый lean P2C-LIF control

30.10.2026. Scoped plan по senior-architect; продолжение E10, не изменение protocol 2 или public API v1.

## Граница и контракт

Добавить только Go test code. Production Balancer сохраняет обязательный pending tracking для всех политик. Тестовый lean использует тот же Balancer state, New/default P2C-LIF, PCG seed1001, selectLocked, системные часы, mutex, admission, sequence, Lease/Decision, Complete outcome/epoch/clock проверки и Close. Отличия: нет allocation/link/unlink pending node, проверки node ownership и чтения oldest age; owner и completed token всё ещё проверяются. OldestAge у lean всегда0. Ни health transitions, ни estimator policies в этом control не доступны. Не выдавать его за альтернативный поддерживаемый router.

Тестовый constructor в package routing доступен external routing_test только в test build. Обычный импорт routing не получает новых exports. Общий worker driver принимает минимальный Pick/Complete interface; один измерительный helper сохраняет прежний цикл BenchmarkE10Cycle. Новый opt-in BenchmarkE10Accounting имеет варианты full/lean, N={4,32,128}, C={1,64}; оба используют одну barrier/partition/join/CPU/allocation/wait процедуру и проверяют drained state. Один op — Pick + attempted-success Complete, zero service. Каждая cell будущего collector должна исполняться отдельным процессом.

Это сравнение всего исключённого tracking path, включая ownership/age diagnostics и allocation/GC effects; не точная изолированная цена pointer operations и не HTTP observer on/off. Полный matched контекст/source/resource/precision gate обязателен перед интерпретацией. Отношение full/lean не является H5 DAE/Peak. Нет вычитания независимых p99 или предположения, что instrumentation бесплатно.

## Данные, бюджет и риски

Новые raw/schema/CLI/publisher в этой задаче не добавляются. Существующие collector/parser/V08 принимают только BenchmarkE10Cycle и не должны молча принять accounting rows. Lean coverage остаётся unavailable до отдельного bounded collector/reader с registered order/repeats/source и реальных samples. Сетка control —12cells, будущие10repeats дали бы120отдельных samples в дополнение к180G3; этот prospective бюджет не означает запуск или его согласование. Перед измерениями отдельно readiness/фиксированный план. Новых нагрузочных или timing measurements сейчас нет.

Риск drift между lean и production ограничивают deterministic overlapping lease trace/full selection parity, drain/accounting/invalid-token tests; при изменении Pick/Complete пересмотреть test clone. Сходство не доказывает эквивалентность в динамическом health workload. Риск неявного запуска ограничен opt-in benchmark names: обычный go test выполняет лишь bounded functional tests.

## Проверка и checklist

1. Тесты exact selection parity при одновременных leases, out-of-order Complete, zero inflight, nil/foreign/duplicate/invalid outcomes, closed/draining и broken clock release.
2. Реализовать test-only lean и общий driver; не менять production files, policy formulas или main matrix.
3. Focused Go/race, full Go tests/vet/build и external consumer; benchmark measurements не запускать.
4. Проверить diff/API build boundary, обновить T16/T17 handoff/evidence. Новый stacked draft PR до успешного hosted CI не сливать. Fast HTTP, raw lean adapter, H5 и научные gates остаются открытыми.
