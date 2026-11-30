# Этапы и контрольные точки

**30.11.2026:** актуальная постановка — [ADR0069](../adr/0069-http-router-study-revision.md), программа — [P2-HTTP-1 revision2](../experiments/http-router-amendment-v2.md), работы — [W1–W7](../architecture/http-router-study-plan.md). G1 и обязательная независимая проверка DAE разделены; проект12 diagnostic +62 main runs. Ниже сохранена историческая декомпозиция protocol2, не новая обязательная очередь468/738. T-ID сохраняются; документационная ревизия не закрывает Issues или scientific gates. Фактическая готовность — PROJECT_STATUS.

| Milestone | Вход | Gate выхода | Не разрешается до gate |
|---|---|---|---|
| M0 Contracts | Документационный handoff | T01–T03, AC02; версии/host/public API известны | Писать service API по догадке |
| M1 MVP | Shared contracts | T06 до T05; T04–T08, AC03/04/06 и contract-часть AC15 (финальное reproduction в M6) | Сравнивать эффективность алгоритмов |
| M2 Baselines | Корректный dataplane | T09–T10, pinned Peak/Ema source-trace review | Объявлять собственный метод лучше RR |
| M3 Candidate | Strong baselines | T11, ablation/negative tests | Считать комбинацию доказанной новизной |
| M4 Infrastructure | Все политики | T12–T15/T17/T18, AC07/08 | Запускать длительную финальную серию |
| M5 Preregistered | Pilot calibrated | T16/T19, AC09/10; native precision и H1 sample/timeline gates | Подбирать параметры на main seeds |
| M6 Evidence | Frozen protocol | T20/T21 общий order, T22–T25, AC11–13/15 | Писать окончательные численные выводы без CI |
| M7 Defense-ready | Validated results | T26–T28, AC14 | Объявлять ВКР готовой при отсутствующих данных |

Владелец gates — автор ВКР; Sol готовит конкретное evidence. Issue закрывается при выполнении собственных acceptance checks, а milestone — когда все его обязательные задачи закрыты. Частичный результат отмечается как partial с оставшимися пунктами, не как завершённый.

Текущий этап: **документационная ревизия protocol2 подготовлена; M0 реализации ещё не начат**. Подготовка repository/Issues не означает выполнение T01–T28.
