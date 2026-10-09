# Передача проекта GPT-6.1 Sol

Дата: 09.10.2026. **Это передача исследовательского проекта к будущей реализации, не отчёт о готовом ПО.** Сейчас подготовлены документация, backlog и GitHub-репозиторий; router, replicas, runner, анализ и экспериментальные результаты отсутствуют. Необходимо отдельное поручение пользователя начать разработку.

## 1. Цель

Реализовать и проверить стенд ВКР «Разработка и экспериментальное исследование методов адаптивной маршрутизации запросов в реплицированном сервисе при изменяющейся нагрузке», затем выполнить зарегистрированные эксперименты. Научная цель — установить область полезности конкретной модификации P2C, а не обеспечить заранее обещанный выигрыш.

Минимальный защищаемый вклад: собственная корректная реализация, fair comparison сильных методов, воспроизводимые artifacts и честные ограниченные выводы. DAE — исследуемая комбинация эвристик; приоритет и универсальность не доказаны.

## 2. Окончательная архитектурная база v1

Один Go router видит весь пользовательский поток. Он получает HTTP/1.1 POST /v1/work, выбирает одну из N=4 stateless-реплик и делает ровно одну upstream attempt. Все методы имеют общий transport, deadlines, admission, accounting и UP/DOWN health. Replica — bounded FIFO Q=64 и c=4 workers; delay workload mean 10 ms, дополнительный CPU-профиль с фиксированным объёмом операций. Обработка ошибок и cancellation обязательны.

Go experiment runner управляет Compose lifecycle, k6, warmup/measurement/drain и fault timeline. k6 arrival-rate моделирует внешний поток, одна итерация — один запрос. Prometheus/Grafana диагностируют; policies не читают их. Python читает immutable raw files и строит aggregates/CI/figures. Нет БД, state synchronization, retries, hedging, gRPC, autoscaling и нескольких routers.

Architecture diagrams: [system-overview](docs/architecture/system-overview.md), [data-flow](docs/architecture/data-flow.md). Boundary decisions: [design-decisions](docs/architecture/design-decisions.md).

## 3. Обязательный порядок чтения

1. [AGENTS.md](AGENTS.md), [PROJECT_STATUS.md](PROJECT_STATUS.md), этот файл.
2. [Problem statement](docs/research/problem-statement.md), [hypotheses](docs/research/hypotheses.md), [contribution](docs/research/contribution.md).
3. [Literature review](docs/research/literature-review.md), [related work](docs/research/related-work.md), [references](docs/research/references.md), [relevance](docs/research/relevance.md).
4. Все шесть `docs/architecture/` документов; особенно interfaces и algorithms.
5. Все четыре `docs/requirements/`; acceptance является gate, а не пожеланием.
6. `docs/experiments/`: configurations → metrics → scenarios → methodology → statistical-analysis → reproducibility → expected-visualizations.
7. `docs/development/`: tasks → milestones → testing-strategy → implementation-guide → definition-of-done → roadmap → github-tracking.
8. `docs/thesis/` для формирования результатов и записки; введение пока draft.

Если фактические возможности инструмента отличаются от проекта, проверить документацию выбранной версии и оформить изменение; не придумывать API по названию.

## 4. Точная последовательность реализации

T01 → T02 → T03 → T04 → T05 → T06 → T07 → T08 → T09 → T10 → T11. Затем T12 → T13 → T14 → T15 → T17 → T18 → T16 → T19. Аналитику T17 следует проверить на fixtures до пилота. После freeze: T20 → T21 → T22 → T23 → T24 → T25 → T26 → T27 → T28. Независимые задачи могут выполняться параллельно только при сохранении dependencies из tasks; основной последовательный путь выше не требует пересмотра архитектуры.

MVP заканчивается RR/Random через тот же lifecycle, который используют остальные политики. Нельзя перескочить сразу к «умному» score, оставив accounting или генератор непроверенным.

## 5. Алгоритмические обязательства

IDs: `round_robin`, `random`, `least_inflight`, `p2c_lif`, `p2c_ewma`, `p2c_peak_ewma`, `p2c_dae`. Точные формулы только в [algorithms.md](docs/architecture/algorithms.md); не заменять по памяти библиотечным вариантом с тем же именем.

DAE: P2C score из max двух time-based EWMAs и β·oldest pending age, умноженный на n+1. Epoch и cancellation правила общие. RTT baselines и DAE имеют одинаковый ε wrapper в основной серии; в отчёте прямо обозначить, что Peak baseline — специфицированный вариант, не полная Finagle replica. Все n_i и pending list поддерживаются у всех методов; lean-baseline нужен отдельно для цены instrumentation.

## 6. Правила изменений и качества

Одна reviewable задача/логический diff, T-ID в commit и Issue. Сначала прочитать существующие документы/код, не перезаписывать незнакомые изменения. Использовать typed config/outcomes, explicit units, bounded resources, deterministic seed mapping, context cancellation. Network/disk I/O не под state mutex. Нет secret literals и публичных admin endpoints.

Дефект формулы/семантики исправляется вместе со спецификацией и tests. Оптимизация concurrency после evidence; сравнение с прежним вариантом на том же host. Не переносить результаты старого кода на новый commit.

## 7. Тестирование и приёмка каждой задачи

Каждая T-задача содержит description, цель, prerequisites/dependencies, priority, expected changes, acceptance, verification и complexity. Выполнить все acceptance пункты, приложить конкретные checks и outcomes, затем закрыть Issue. Общие правила — [testing-strategy](docs/development/testing-strategy.md) и [definition-of-done](docs/development/definition-of-done.md).

Критические проверки: physical one-attempt; queued/running cancel; n≥0 и ровно одно Complete; old epoch; no healthy; independent health streaks; равномерные ties; peak idle decay; β=0/равные τ ablations; raw completeness; correct quantile cohort; block bootstrap; interrupted runner cleanup. Успешный запуск процесса не равен успешному тесту, а маленький fixture не равен научному результату.

## 8. Дисциплина экспериментов

Сначала direct replica calibration, generator headroom и fixed-target proxy/microbench. Выбрать C_ref по общему критерию; α одинаков для сравниваемых policies. Всегда сохранять actual send rate, drops, errors, SLO violations, goodput и resources рядом с tail latency. Timeout — censored execution, не success.

Pilot IDs 1001–1003; main 2001–2010 или заранее выбранные до 2020. Tuning budget одинаков для RTT-методов. До main data зафиксировать n, profiles, parameters, warmup/durations, hypothesis rules, exclusions и runtime budget. Основной план core: 1260 valid runs, около 156 h без пилота и дополнительных серий. Не запускать такой объём без предварительной проверки ресурсов/диска и плана.

Сохранять invalid runs, null/censoring и отрицательные результаты. Не добавлять seeds до желаемой значимости. Reported number → analysis inputs → immutable raw → config/commit должно прослеживаться автоматически.

## 9. Документация и архитектурные изменения

PROJECT_STATUS обновлять после каждой milestone: completed, pending, tested, limits. README runnable commands добавлять только после исполнения. Изменения interfaces/algorithms/metrics/configurations отражать во всех ссылочных документах и task criteria. Не копировать одинаковые формулы по десяткам файлов.

Значимые изменения: senior-architect, если доступен; ADR под `docs/adr/NNNN-title.md` с alternatives, последствиями, validation и T-ID. До freeze — новая версия проектного решения; после freeze — новый experiment ID и сохранение старой серии. Изменение primary endpoint после данных отмечается exploratory.

## 10. Открытые решения и внешние зависимости

O01/O02: hardware и реальные требования вуза. O03: pinned версии выбираются после проверки доступности. O04: C_ref/VU/n/durations после пилота. O05: долговечное приватное хранилище raw и доступ руководителя. O06: GitHub Project требует недостающих прав; пользоваться Issues/roadmap. Формат окончательной библиографии согласовать с нормами университета; проверенные записи находятся в references.

Не требуется заново выбирать HTTP/gRPC, БД, архитектуру policy или baseline набор: решения уже приняты. Если руководство ВКР потребует другое, оформить scope change, а не незаметный fork требований.

## 11. Первая конкретная задача

**Начать с T01.** Прочитать постановку/границы, проверить текущий workspace/remote, собрать hardware inventory без изменения окружения, перечислить необходимые сведения от автора о календаре и методических требованиях. Записать подтверждённое и неизвестное в docs, не считать согласование полученным автоматически. Если сведения об университете временно недоступны, сохранить их как предварительные; технически независимую часть T02 можно готовить после фиксации целевого host.

Первое программирование — **T02/T03 после задания на реализацию**: machine-readable contracts и минимальный Go module/CI. В текущей поставке ни эти schemas, ни каркас намеренно не созданы.

## 12. Финальное принятие проекта

Завершение — AC01–AC14, valid artifacts, independent reproduction, записка/защита и честный отчёт о границах. Если DAE не выигрывает, не менять цель на получение красивого числа: защитить проверенные отрицательные результаты, объяснить механизм и достаточность простого метода в наблюдённых условиях.
