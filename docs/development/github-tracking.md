# GitHub: репозиторий и задачи

Ниже исторический снимок создания 09.10.2026. Текущие статусы реализации — [PROJECT_STATUS](../../PROJECT_STATUS.md) и GitHub Issues/Project; таблица «на передачу» не отражает последующее закрытие инженерных задач.

Проверено 09.10.2026. [Репозиторий adaptive-request-routing](https://github.com/hedw1qqq/adaptive-request-routing) создан в аккаунте hedw1qqq; GitHub API возвращает visibility=PRIVATE. Issues включены. Локальная ветка main, origin настроен на этот репозиторий. Начальный commit/push и финальная проверка фиксируются в documentation-audit.md.

Созданы 28 открытых Issues с описанием, целью, предпосылками, зависимостями, приоритетом, ожидаемыми изменениями, приёмкой, проверкой и сложностью. В Issue используются стабильные T-ID; каноническая детализация — [tasks.md](tasks.md). Порядок и gates — [roadmap.md](roadmap.md), [milestones.md](milestones.md).

## GitHub Project

09.10.2026 по повторному поручению автора через gh создан приватный [adaptive-request-routing — Project №5](https://github.com/users/hedw1qqq/projects/5), ID PVT_kwHOCEd_us4BmY6A. Репозиторий связан с Project. Поля: Status (Todo/In Progress/Done), Этап M0–M7, Приоритет P0/P1, Сложность S/M/L. Все28 Issues включаются в Todo, поскольку реализация не начата. Проверка фактической синхронизации записана в documentation-audit.md. Иные ранее существовавшие проекты не изменялись.

Тексты Issues синхронизируются из tasks.md по T-ID; scope/acceptance зависят от protocol2 и public API v1. Обновление спецификации не закрывает Issue. Зависимости в body сохраняются; отдельные GitHub sub-issues/автоматизации не создавались.

| ID | Issue | Состояние на передачу |
|---|---|---|
| T01 | [Согласовать scope, оборудование и правила ВКР](https://github.com/hedw1qqq/adaptive-request-routing/issues/1) | Не начато |
| T02 | [Закрепить схемы v1 и версии инструментов](https://github.com/hedw1qqq/adaptive-request-routing/issues/2) | Не начато |
| T03 | [Создать Go-каркас и базовую CI](https://github.com/hedw1qqq/adaptive-request-routing/issues/3) | Не начато |
| T04 | [Реализовать управляемую реплику](https://github.com/hedw1qqq/adaptive-request-routing/issues/4) | Не начато |
| T05 | [Реализовать HTTP dataplane маршрутизатора](https://github.com/hedw1qqq/adaptive-request-routing/issues/5) | Не начато |
| T06 | [Реализовать публичную библиотеку и reservation/accounting](https://github.com/hedw1qqq/adaptive-request-routing/issues/6) | Не начато |
| T07 | [Реализовать общий health manager](https://github.com/hedw1qqq/adaptive-request-routing/issues/7) | Не начато |
| T08 | [Реализовать Round Robin и Random](https://github.com/hedw1qqq/adaptive-request-routing/issues/8) | Не начато |
| T09 | [Реализовать LIF и P2C-LIF](https://github.com/hedw1qqq/adaptive-request-routing/issues/9) | Не начато |
| T10 | [Реализовать EWMA и Peak baselines](https://github.com/hedw1qqq/adaptive-request-routing/issues/10) | Не начато |
| T11 | [Реализовать DAE и его абляции](https://github.com/hedw1qqq/adaptive-request-routing/issues/11) | Не начато |
| T12 | [Реализовать наблюдаемость](https://github.com/hedw1qqq/adaptive-request-routing/issues/12) | Не начато |
| T13 | [Реализовать генератор и два клиентских измерителя](https://github.com/hedw1qqq/adaptive-request-routing/issues/13) | Не начато |
| T14 | [Реализовать runner и fault timeline](https://github.com/hedw1qqq/adaptive-request-routing/issues/14) | Не начато |
| T15 | [Реализовать артефакты и архивирование](https://github.com/hedw1qqq/adaptive-request-routing/issues/15) | Не начато |
| T16 | [Откалибровать компоненты, точность и провести пилот](https://github.com/hedw1qqq/adaptive-request-routing/issues/16) | Не начато |
| T17 | [Реализовать проверяемую аналитику](https://github.com/hedw1qqq/adaptive-request-routing/issues/17) | Не начато |
| T18 | [Проверить интеграцию и изоляцию эксперимента](https://github.com/hedw1qqq/adaptive-request-routing/issues/18) | Не начато |
| T19 | [Заморозить основной протокол](https://github.com/hedw1qqq/adaptive-request-routing/issues/19) | Не начато |
| T20 | [Выполнить основную сравнительную серию](https://github.com/hedw1qqq/adaptive-request-routing/issues/20) | Не начато |
| T21 | [Выполнить абляции и негативный контроль](https://github.com/hedw1qqq/adaptive-request-routing/issues/21) | Не начато |
| T22 | [Измерить накладные расходы](https://github.com/hedw1qqq/adaptive-request-routing/issues/22) | Не начато |
| T23 | [Проверить CPU-профиль и чувствительность](https://github.com/hedw1qqq/adaptive-request-routing/issues/23) | Не начато |
| T24 | [Сформулировать результаты и ограниченные выводы](https://github.com/hedw1qqq/adaptive-request-routing/issues/24) | Не начато |
| T25 | [Независимо воспроизвести процедуру](https://github.com/hedw1qqq/adaptive-request-routing/issues/25) | Не начато |
| T26 | [Подготовить пояснительную записку](https://github.com/hedw1qqq/adaptive-request-routing/issues/26) | Не начато |
| T27 | [Подготовить защиту и демонстрацию](https://github.com/hedw1qqq/adaptive-request-routing/issues/27) | Не начато |
| T28 | [Финальный аудит и передача](https://github.com/hedw1qqq/adaptive-request-routing/issues/28) | Не начато |
