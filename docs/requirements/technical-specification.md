# Техническое задание на ВКР

Актуализация постановки30.11.2026 (HTTP/schema/API v1 сохраняются; runtime protocol2). **Проектное ТЗ; не заменяет утверждённое задание кафедры.** Заказчик результата — автор ВКР; личный вклад и использование инструментов отражаются в записке по факту. Сроки и формы согласования с университетом неизвестны.

## Основание и назначение

Разработать систему по теме «Разработка адаптивного маршрутизатора HTTP-запросов для реплицированного сервиса при изменяющейся нагрузке». Цель: «Разработать адаптивный маршрутизатор HTTP-запросов для реплицированного сервиса и экспериментально оценить, снижает ли он по сравнению с циклической маршрутизацией долю запросов, для которых клиент не получил корректный ответ за отведённое время, при изменении интенсивности запросов и производительности реплик». Цель и границы определены в [problem-statement.md](../research/problem-statement.md). Изначальный этап документации завершён;09.10.2026 автор разрешил инженерную реализацию. Фактический объём кода, проверок и незавершённых задач указан в [PROJECT_STATUS.md](../../PROJECT_STATUS.md); основная confirmatory-серия отдельно требует согласования бюджета.

## Состав программного результата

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

Исходный код реализации и tests; закреплённые зависимости/образы; runnable configs; runner и analysis entry points; raw artifacts в согласованном хранилище; final figures/tables; пояснительная записка; материалы защиты; README/status/handoff и ADR. В репозитории есть код, tests и runnable functional configs; binaries строятся из исходников. Это не означает завершённых итоговых измерений, квалифицированной capacity или готовой записки.

## Изменение ТЗ

Малые уточнения — issue и diff документа. Изменение контракта, набора обязательных методов, workload, primary endpoint или статистического правила — ADR и обновление связанных требований до затронутых runs. После freeze старый protocol/data остаётся неизменным; новый имеет новый experiment ID.

Решения после аудита: [ADR0001](../adr/0001-audit-revision.md). Полный protocol2 остаётся default-only по S1–S7. Для новой темы предложен отдельный сокращённый [P2-HTTP-1](../experiments/http-router-amendment-v2.md), без переписывания старых registrations; его runtime/analysis ещё требуют реализации. Научная приёмка допускает отрицательный результат, но требует matched ablation, подтверждённой точности измерителя и различения native/full-call claims. Public consumer AC15 — самостоятельный продуктовый gate.
