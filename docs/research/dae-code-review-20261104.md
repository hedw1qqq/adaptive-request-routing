# DAE и базовые политики: аудит реализации 04.11.2026

**30.11.2026:** анализ ниже сохранён как датированное evidence. Текущий план проверки DAE — обязательная независимая серия C и отрицательный D в [редакции2](../experiments/http-router-amendment-v2.md). Старые числа повторов не являются актуальным бюджетом.

Основа: `31fc925`, [algorithms](../architecture/algorithms.md), `routing/{config,selection,estimators,decision,balancer}.go`, formula/lifecycle tests. Это проверка семантики кода; производительность и положительный эффект не следуют из unit tests.

## Политики и реальные различия

| Стратегия | Что реализовано | Существенная граница |
|---|---|---|
| RR | Cursor по текущему healthy pool, O(1) | Не видит скорость; membership меняет последовательность |
| Random | Uniform по healthy, seeded PCG, O(1) | Краткосрочная дисперсия; не адаптируется до health |
| LIF | Полный argmin in-flight, равномерные ties, O(N) | In-flight не серверная очередь и не остаточная работа |
| P2C-LIF | Два различных uniform кандидата, минимум n, O(1) | Может пропустить глобально свободную реплику |
| P2C-EWMA | Completion-only τ2s, `(n+1) max(r_min,e)`, ε=.02 | Нет новых latency samples до завершения; n уже отражает накопление |
| P2C-Peak-EWMA | τ5s, immediate peak, Observe(0) при decision read, zero/cold penalty | Source-pinned scalar, собственные health/error/transport/wrapper |
| DAE | max fast/slow/β capped oldest age, умноженный на n+1; ε=.02 | Heuristic score, не прогноз latency |
| DAE-no-age | β=0, прочие параметры совпадают | Причинный контраст age только при matching config/seed/conditions |
| Остальные variants | DAE/single, DAE/no_explore; Peak/with_age, Peak/no_explore | Реализованы; необязательны для сокращённой серии |

Регистрация политик сейчас закрытая: enum/Validate/switch, а не внешний plugin registry. Новую встроенную стратегию можно добавить, не меняя dataplane, но с изменением самого пакета/конфигурации и тестов. «Расширяемая библиотека» означает эту модульную границу, а не загрузку пользовательской policy без пересборки. Публичный пакет и внешний `tests/consumer` существуют. Transport-free библиотека не является готовым универсальным reverse proxy: HTTP-адаптер обслуживает заданный `/v1/work` JSON-контракт, без произвольных path/body/streaming/TLS termination.

## Возраст и lifecycle

`Pick` под одной mutex выбирает и резервирует; linked list каждой replica упорядочен по монотонному reserve time. `Complete` удаляет конкретный узел за O(1), в том числе при out-of-order завершении. `oldestAge` берёт голову списка; пустой список даёт0. Это корректный **возраст reservation на router**, включающий transport/queue, а не attained service и не время самого старого worker job.

Pending учитывает все живые leases, включая старые epochs после DOWN/UP. Это намеренный контракт: старый запрос ещё занимает обязательство, но late completion старого epoch не обучает новую оценку. Ошибка часов освобождает lease без обучения; foreign/double-complete отвергаются. Snapshot читает age и copies estimators, не вызывает Peak Get и не меняет RNG. Tests: `TestPendingRemovalAndBoundedInternalStorage`, `TestDAEEpochResetRetainsOldPending`, lifecycle и concurrency suites.

## Две шкалы, completed-only bias и ранняя реакция

`f,s ← x(1−exp(−Δ/τ)) + old·exp(−Δ/τ)` с τ_f=.5s, τ_s=5s. Обе используют Δ от предыдущего eligible completion. `b=max(1µs,f,s)`, `score=(n+1)max(b,.5 min(A,2s))`. При b=10ms age начинает повышать score после A>20ms. Это ещё не изменение выбора: нужен подходящий P2C competitor; exploration и единственный здоровый узел обходят парное сравнение. LIF/P2C-LIF уже реагируют на накопление n; поэтому ранний age не гарантирует более ранний полезный отвод.

Max позволяет fast подниматься быстрее slow и slow удерживать штраф при восстановлении, но **DAE не immediate-peak estimator**. При Δ≈0 новый sample почти игнорируется; при одинаковом timestamp Δ=0 второй sample не влияет вообще. `TestDAECompletionOrderNegativeFixture` явно показывает влияние порядка fast/slow завершений. Это свойство заданной time-weighted EWMA, не найденное несоответствие кода формуле. При плотных быстрых completions длинная latency может получить очень маленький вес; ни max, ни название dual-timescale не устраняют эту проблему автоматически.

До первого медленного завершения f/s сохраняют предыдущие значения, age растёт. При полной паузе всех workers дополнительный сигнал правдоподобно полезен; при одном долгом запросе и трёх свободных workers он может быть ложным штрафом. Контрпример, уже имеющийся в тестах: n=1,A=100ms,b=10ms даёт100ms score; конкурент n=2,b=12ms,малый age даёт36ms. DAE выбирает более занятого кандидата, хотя первый может иметь свободные workers. Это арифметический пример, не замер SLO.

## Ошибки, timeout и recovery

Eligible hard error/queue_full/deadline дают penalty sample2s вместо длительности быстрого отказа. Unsent/client_cancel не обучают; outcome/error сохраняются отдельно. Age ограничен2s, после Complete старый request перестаёт давать age. Общий health снимает replica после трёх passive hard failures; queue_full не увеличивает этот passive counter. Поэтому healthy readyz не гарантирует неизменный UP при timeout. Нельзя приписывать age эффект общего health exclusion.

При latency-only recovery f/s не затухают от бездействия; нужны completions и exploration. ε=.02 — вероятность, не bounded recovery guarantee. После actual UP estimator reset к prior; живые old leases остаются в age/in-flight. Возможны задержанный возврат трафика и повторный штраф. При высокой общей занятости отвод от частично работоспособного узла способен перегрузить остальных; наблюдать per-replica shares, queues, errors и SLO-goodput, а не только уменьшение доли медленного узла.

## Peak и честность сравнения

Повторно прочитаны pinned [PeakEwma.scala](https://raw.githubusercontent.com/twitter/finagle/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/loadbalancer/PeakEwma.scala) и [Ema.scala](https://raw.githubusercontent.com/twitter/finagle/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/util/Ema.scala). Код Go сохраняет scalar cold/peak/decay поведение: немедленный пик, затухание при чтении решения, отсутствие floor10ms. Один captured timestamp и одно чтение на candidate, Snapshot без mutation. `TestPeakPinnedScalarVectors` и `TestPeakSourceTraceAndSnapshot` проверяют это. Однако наш reservation lifetime, penalty2s, health, P2C и ε не делают адаптер всей Finagle. DAE/Peak — сравнение полных политик, не оценка одной добавки age.

DAE/no_age — основной способ проверить добавочный age при том же estimator. `AgeChangesWinner` в default означает фактическое одношаговое отличие от виртуального no-age score; в no_age — гипотетическое отличие при включении age. Их нельзя складывать как фактические age-выборы. Ни один флаг не моделирует будущую очередь альтернативной траектории. Sampled traces не заменяют полные counters.

## Стоимость и исследовательский вывод

P2C score/update/list unlink O(1), estimator memory O(N), общие pending nodes O(C) при bounded MaxInflight4096. Snapshot O(N), full LIF O(N); mutex wait не имеет гарантии O(1). Общий pending tracking есть даже у RR: это честно для выделения scoring, но реальную цену инструментария для продукта нужно измерять full/lean отдельно. CPU/request, allocations, lock contention, event logging и observer on/off пока не заменены оценкой асимптотики.

Внешний предшественник [Hellemans–Van Houdt](https://arxiv.org/abs/2011.08250v2) рассматривает attained service, получаемый от FCFS серверов. Router reservation age с несколькими workers — иной сигнал; опубликованные результаты не доказывают эффективность DAE. Теоретически полезны скрытая общая остановка и сильная деградация до первых ответов; потенциально вредны единичные штатные long jobs, recovery и насыщение. Проверка — [B/C/D/E](../experiments/http-router-amendment-v1.md), без изменения β/τ по результату. Преимущество и научная новизна не установлены; соответствие формуле — отдельный, более узкий результат.
