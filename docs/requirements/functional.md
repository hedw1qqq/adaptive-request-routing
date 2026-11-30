# Функциональные требования

Дополнение для новой ВКР: [ADR0069](../adr/0069-http-router-study-revision.md). F04/F15 и общие contracts сохраняются; будущие F11/F12 coverage относятся к явно frozen design: полному protocol2 **либо** P2-HTTP-1. Пока новая registration не реализована, существующие validators исполняют protocol2; смешивать эти статусы нельзя.

Protocol 2, API v1. MUST — обязательно для приёмки; SHOULD — может быть отложено только с записанным объяснением. Точные контракты не дублируются: [interfaces.md](../architecture/interfaces.md), [algorithms.md](../architecture/algorithms.md).

| ID | Требование | Проверяемый результат | Задачи |
|---|---|---|---|
| F01 MUST | Валидировать конфигурацию schema v1 / protocol 2 | Unknown keys, неверные units/ranges/IDs приводят к отказу до run | T02 |
| F02 MUST | Обрабатывать work через одну реплику | Ровно одна upstream attempt на отправленный router request; нет retries | T05 |
| F03 MUST | Реализовать bounded workers/FIFO | Service и queue time наблюдаются отдельно; overflow=503 | T04 |
| F04 MUST | Поддержать A01–A07 | Все политики доступны по стабильным IDs и контракту | T08–T11 |
| F05 MUST | Общий UP/DOWN и deadline | Одинаковое поведение отказов вне scoring | T06–T07 |
| F06 MUST | Корректно отменять запросы | Нет double completion, leaked reservations и очередей | T04–T06 |
| F07 MUST | Управлять delay/CPU workload и faults | Timeline применим/идемпотентен; фактическое применение записано | T04, T14 |
| F08 MUST | Генерировать внешний arrival-rate | Plan/actual/drops видимы, классы детерминированы | T13 |
| F09 MUST | Собирать raw и diagnostics | Полные request events, bounded labels, счётчики потерь; client HTTP status/code проверяются по interfaces | T12, T13, T15 |
| F10 MUST | Запускать из immutable resolved config | Каждый run имеет уникальный ID, manifest и checksums | T14–T15 |
| F11 MUST | Строить все зарегистрированные метрики | Данные и расчёт отделены; правильные cohorts и ошибки | T17 |
| F12 MUST | Сохранить default-only и matched ablation profiles | Параметры protocol2 и матрица S1–S7 frozen, final E09 rates с provenance и registered phases; tuning не выполняется | T14, T19, T21 |
| F13 MUST | Повторить run и анализ на чистом checkout | Достаточно documented inputs, секреты не требуются | T25 |
| F15 MUST | Предоставить публичную Go-библиотеку routing | Внешний consumer module, lease/Close lifecycle, typed errors по public-api | T03,T06,T25 |
| F14 SHOULD | Наглядно наблюдать работу в Grafana | Ready/queue/rates/errors, одинаковые panels всех policies | T12 |

Нефункциональные constraints могут сделать run invalid, но не разрешают silently удалять его данные. Вне scope: retries, hedging, gRPC, autoscaling, stateful storage, публичная эксплуатация.
