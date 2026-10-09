# Фактическое состояние проекта

Дата: 09.10.2026. Этап: **исследовательское и документационное проектирование**. Реализация и эксперименты не выполнялись.

## Подготовлено

- Постановка проблемы, scope, гипотезы, критерии вклада и обзор проверенных первоисточников.
- Архитектура v1, Mermaid-схемы, контракты, общие health/accounting/transport правила.
- Спецификации шести baselines и DAE с абляциями и ограничениями.
- Методика calibration/pilot/main study, сценарии E01–E11, raw formats, статистический план и validity controls.
- Требования, приёмка, 28 задач, milestones, roadmap и подробная передача Sol.
- Черновик введения и планы записки/защиты; университетские нормы отмечены предварительными.

## Не выполнено

Go/Python/k6 код, runtime schemas/configs, CI, контейнеры и dashboards; correctness tests стенда; calibration и исследования; реальные figures/tables; доказательство эффективности или новизны DAE; утверждение задания кафедрой. Все T01–T28 остаются открытыми.

## GitHub и проверка поставки

Приватный репозиторий **hedw1qqq/adaptive-request-routing** создан; visibility=PRIVATE проверено через GitHub API. Ветка main и origin настроены; начальный commit 2237bd2 отправлен. Опубликованы 28 открытых Issues. GitHub Project не создан: текущему токену не хватает scope read:project; права не изменялись.

Проверены 40 обязательных документов (42 Markdown с дополнительными audit/tracking), 122 локальные ссылки и зависимости всех задач; реализация отсутствует намеренно. Подробности: [github-tracking.md](docs/development/github-tracking.md), [documentation-audit.md](docs/development/documentation-audit.md). Эти проверки не заменяют выполнение будущих T-задач.

## Следующий шаг

Получить поручение на реализацию и выполнить T01 по [HANDOFF_TO_SOL.md](HANDOFF_TO_SOL.md). Открытые вопросы O01–O06 перечислены в [design-decisions.md](docs/architecture/design-decisions.md). Основная матрица требует значительного machine time; до main runs подтвердить бюджет и storage.
