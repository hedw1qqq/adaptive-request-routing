# Дорожная карта

**30.11.2026:** актуальная постановка — [ADR0069](../adr/0069-http-router-study-revision.md), программа — [P2-HTTP-1 revision2](../experiments/http-router-amendment-v2.md), работы — [W1–W7](../architecture/http-router-study-plan.md). G1 и обязательная независимая проверка DAE разделены; проект12 diagnostic +62 main runs. Ниже сохранена историческая декомпозиция protocol2, не новая обязательная очередь468/738. T-ID сохраняются; документационная ревизия не закрывает Issues или scientific gates. Фактическая готовность — PROJECT_STATUS.

Это план будущей разработки; сроки ориентировочные и зависят от оборудования, календаря ВКР и проверки результатов человеком. Автоматическая генерация кода не отменяет этапы валидации.

| Этап | Задачи | Выход | Оценка календарного диапазона |
|---|---|---|---|
| M0 Scope и контракты | T01–T03 | Согласованные ограничения, schemas, pinned environment | Неделя 1 |
| M1 MVP | T04–T08 | Replica + router, accounting/health, RR/Random | Недели 2–3 |
| M2 Baselines | T09–T10 | LIF/P2C/EWMA/Peak с формульными тестами | Неделя 4 |
| M3 Собственный метод | T11 | DAE и ablation configs | Неделя 5 |
| M4 Экспериментальная инфраструктура | T12–T15, T17–T18 | Runner, k6, raw/archive, аналитика | Недели 4–6, независимые части можно вести параллельно |
| M5 Пилот и регистрация | T16, T19 | C_ref, precision gates, fixed default-only protocol | Неделя 7 |
| M6 Исследование | T20–T25 | Данные, CI, overhead, sensitivity, reproduction | Недели 8–10+ |
| M7 Записка и защита | T26–T28 | Thesis, slides, demo, final audit | Недели 11–12+ |

Оценки предполагают одного ответственного автора. Это не обязательные сроки университета. S1–S7 protocol2: 468 runs и 57.8333 h при n10/default warmup; n20 даёт738 runs/90.5417 h. Это расчёт без startup/invalid/pilot/calibration/E10/T25; runner планирует их отдельно. Следует зарезервировать отдельный измерительный host и backup storage.

## Порядок реализации

Начать с T01, затем T02/T03, публичный lifecycle T06, потом T04/T05. Корректность транспорта, очередей и lifecycle должна предшествовать оптимизациям и собственному score. После baselines внедрить DAE. Infrastructure/analysis можно разрабатывать на маленьких hand-checked fixtures; запрещено называть fixtures результатами исследования. Перед main runs обязательны T18 и T19.

## Управление объёмом

Не добавлять gRPC, несколько routers, RL, production database, dashboards ради внешнего вида и autoscaling до AC13. Если календарь короче плана, до freeze согласовать сокращение secondary descriptive series; сохранить сильный Peak baseline, ablation no-age, H1/H2/H3 и корректную статистику. Нельзя сокращать исследование по тому, где собственный метод проиграл.

План следующей задачи, её критерии и сложность: [tasks.md](tasks.md). Текущее фактическое выполнение: [PROJECT_STATUS.md](../../PROJECT_STATUS.md).

T20 и T21 используют общий frozen order schedule: variants не откладываются до завершения всех defaults. T25 дополнительно требует36 reproduction runs и внешний consumer; это отдельный бюджет, не расширение confirmatory n.
