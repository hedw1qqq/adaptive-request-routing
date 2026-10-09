# ADR 0001 — Коррекция исследования и публичная библиотека

Дата: 09.10.2026. Статус: принято в рамках поручения автора исправить документацию после аудита. Реализация не начата. Версия исследовательского протокола — **2**; HTTP/schema_version остаётся 1, поскольку данных и реализации v1 нет. При любом будущем изменении смысла raw schema повышать её версию.

## Контекст и варианты

Аудит commit 05decba выявил смешение эффекта age с floor/decay/двумя EWMA, недостаточную точность H2, неполный prior art и чрезмерную матрицу. Варианты: сохранить прежний протокол; полностью заменить алгоритм; сохранить DAE как гипотезу, исправив контроль и измерения. Выбран третий: он отвечает теме без новой инфраструктуры.

## Решения и границы

1. A06 воспроизводит скалярную Peak-EWMA метрику по закреплённым PeakEwma.scala и Ema.scala Finagle [R06](../research/references.md#r06). P2C sampling, HTTP lifetime, health/error penalties и ε — явные адаптации стенда, не копия всей Finagle.
2. H1: DAE против DAE-no-age, одинаковые параметры кроме β; первые 5 s E05a. H2: их non-inferiority в E01; H3: DAE против Peak как сравнение **полных политик**, без атрибуции age. Канонические правила — [hypotheses](../research/hypotheses.md).
3. Полный client-call interval сохраняется для SLO. H2 использует native k6 Response.timings.duration (без DNS/connect); отдельный precision gate и полное время рядом исключают подмену end-to-end утверждением.
4. Основная серия default-only. Матрица [scenarios](../experiments/scenarios.md) — 468 valid workload runs при n=10 плюс отдельно учтённые pilot/calibration/E10. Все семь policies реализуются; не все сравниваются во всех cells.
5. Публичный Go package routing, общая state machine и accounting внутри библиотеки; HTTP/probes/runner снаружи. Контракт — [public-api](../architecture/public-api.md). Статический membership, instance-owned leases, Close/drain и typed errors.
6. Добавить Hellemans–Van Houdt; pending age не равен attained service или residual work. Приоритет изобретения не заявляется.

## Затронутые модули, данные и риски

Документы research/architecture/experiments/requirements/development, handoff и существующие Issues T01–T28. Меняются проектные policy semantics, гипотезы, матрица, поля raw/manifest и граница API. Никаких миграций данных: экспериментов нет. Старый протокол сохранён в Git, повторно применять его H1/H2 к новой серии нельзя.

Риски: H1 может не проявиться; 5 s могут дать мало событий; native duration не end-to-end; cold penalty отличает Peak от DAE; единичный long request может штрафовать свободную реплику. Меры: matched ablation, ранняя диагностика, precision/sample gates, negative controls, явная граница утверждений. Наблюдение и выбор не должны иметь скрытой связи через Snapshot.

## Проверка и последовательность

- [x] Уточнить формулы, baseline, абляции и научные источники.
- [x] Согласовать H1–H3, метрики, статистику и сокращённую матрицу.
- [x] Описать public API, ownership и lifecycle.
- [ ] В будущем T02/T03/T06: реализовать контракт и внешний consumer test.
- [ ] T10/T11: проверить эталонные трассы и контрпримеры.
- [ ] T13/T16: подтвердить фактическую точность измерителя.
- [ ] T19: freeze hardware, n, timeline precision и весь протокол.
- [ ] T20–T25: выполнить исследование и воспроизведение.

Документационные пункты не означают выполнение соответствующих T-задач.
