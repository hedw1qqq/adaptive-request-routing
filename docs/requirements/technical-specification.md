# Техническое задание на ВКР

Документационная ревизия 2 (HTTP/schema/API v1), 09.10.2026. **Проектное ТЗ; не заменяет утверждённое задание кафедры.** Заказчик исследовательского результата — автор ВКР; разработчик следующего этапа — GPT-6.1 Sol под контролем автора. Сроки и формы согласования с университетом неизвестны.

## Основание и назначение

Создать стенд и провести исследование по теме адаптивной маршрутизации в реплицированном сервисе. Цель и границы определены в [problem-statement.md](../research/problem-statement.md). Изначальный этап документации завершён;09.10.2026 автор разрешил инженерную реализацию. Фактический объём кода, проверок и незавершённых задач указан в [PROJECT_STATUS.md](../../PROJECT_STATUS.md); основная confirmatory-серия отдельно требует согласования бюджета.

## Состав будущего продукта

Публичная Go-библиотека routing (public-api v1), Go HTTP-router как адаптер с семью policies и variants, Go replica с bounded workload, Go runner, k6 scenarios, Compose deployment, Prometheus/Grafana diagnostics, Python analysis, schemas и artifact verification. Основной протокол HTTP/1.1; Linux — эталонная среда. Система не имеет persistent business data; долговременные данные — материалы экспериментов.

## Требования и нормативная база

Функциональные F01–F15 и нефункциональные NF01–NF12 обязательны в обозначенном приоритете. Числовые параметры — [configurations.md](../experiments/configurations.md). Формулы — [algorithms.md](../architecture/algorithms.md). Структура документов следует запросу автора, а не заявленному ГОСТ. Применимые вузовские стандарты, титульные листы, объём глав и требования к защите согласуются отдельно, без выдуманных ссылок на нормативы.

## Вход и выход

Входы: resolved YAML, workload/routing/fault seeds, образ окружения, scenario timeline. Выходы: immutable manifest/raw events, valid/invalid verdict, per-run aggregates, paired effect estimates/CI и публикационные визуализации. У каждого вывода есть ссылка на входные hash и метод расчёта.

## Этапы

M0 — согласование scope и host; M1 — MVP proxy/replicas/accounting; M2 — baselines; M3 — DAE и ablations; M4 — experiment/data infrastructure; M5 — pilot/preregistration; M6 — main study/validation; M7 — thesis/defense. Точные gates: [milestones.md](../development/milestones.md). Декомпозиция: [tasks.md](../development/tasks.md).

## Порядок приёмки

Проверка контрактов → unit/integration/race → short end-to-end tests → calibration → frozen protocol → main runs → independent reproduction → научная интерпретация. Успех научной гипотезы не является требованием корректности ПО. При отрицательном результате сохраняются данные и ограниченные выводы.

## Комплект поставки

Исходный код будущей реализации и tests; закреплённые зависимости/образы; runnable configs; runner и analysis entry points; raw artifacts в согласованном хранилище; final figures/tables; пояснительная записка; материалы защиты; README/status/handoff и ADR. В текущей поставке отсутствуют runnable configs, binaries и результаты — это явно отражается в PROJECT_STATUS.

## Изменение ТЗ

Малые уточнения — issue и diff документа. Изменение контракта, набора обязательных методов, workload, primary endpoint или статистического правила — ADR и обновление связанных требований до затронутых runs. После freeze старый protocol/data остаётся неизменным; новый имеет новый experiment ID.

Решения после аудита: [ADR0001](../adr/0001-audit-revision.md). Основной эксперимент default-only по S1–S7, не полное произведение семи policies/сценариев. Научная приёмка допускает отрицательный результат, но требует matched ablation, подтверждённой точности измерителя и различения native/full-call claims. Public consumer AC15 — самостоятельный продуктовый gate.
