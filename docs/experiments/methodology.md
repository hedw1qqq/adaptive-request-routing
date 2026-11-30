# Методика исследования — protocol 2

**Область:** ниже сохранён protocol 2. Для новой темы предложено [P2-HTTP-1](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md): другой будущий объём, инженерный G1 и обязательные независимые C-age/C-Peak, ещё без runtime/freeze. Старые H1–H5, численные правила и зарегистрированные/raw артефакты не переименовываются. Новый план не исполняется существующим CLI автоматически.

Проект протокола после аудита, **ещё не финальная preregistration**: основной серии нет. Фактические functional/preliminary calibration observations отражены в PROJECT_STATUS и не подменяют main data. Перед main T19 замораживает commit/tag, hardware, измерительную точность, n и матрицу. Canonical contrasts — [hypotheses](../research/hypotheses.md), клетки — [scenarios](scenarios.md).

## 1. Корректность и измерительная цепочка

Сначала малые functional fixtures: уникальные IDs, одна attempt, public lease lifecycle/cancel/drain, bounded queues, outcomes и raw reconciliation. Это проверки ПО, не evidence эффективности. T13 проверяет два разных клиентских интервала по [metrics](metrics.md), native timing precision gate H2 и отсутствие потерь. Fault application uncertainty для H1 должна быть ≤10 ms и проходить boundary sensitivity; иначе сначала исправить timeline, не расширять окно после результатов.

## 2. Независимая калибровка

Реплики: прямой k6→replica sweep отдельно на каждой, затем одновременно четыре равных потока без router. C_ref — максимальный rate, где goodput/offered≥.99, error≤.01 и full-call success p99≤100 ms во всех трёх pilot runs. Сетку между соседними pass/fail уточнить до ≤5% rate; сохранить обе границы. C_ref — SLO reference, не физическая теорема capacity. CPU имеет отдельную C_ref; все delay cells, включая смесь и деградацию, используют здоровую deterministic C_ref, без автоматической перенормировки.

Генератор: no-op endpoint до 1.5×max planned λ, контроль фактической отправки, VU, CPU, stdout/backpressure и drops. Начальный VU=ceil(1.5λ_max·client_timeout_seconds), затем проверка памяти/scheduler; preallocated=max в серии. Open-loop не гарантирует отсутствие generator bottleneck [R09/R10](../research/references.md).

Router: fixed-target forwarding через те же fast endpoints и G3, local spans, CPU, lock wait. Не вычитать p99 независимых распределений. Чистый SelectAndReserve+Complete benchmark отделяет policy/accounting от HTTP. Отдельно проверить instrumentation on/off и lean accounting по E10.

Один host: фиксированные CPU sets/quotas, GOMAXPROCS, memory, network mode; процессы генератора/router/реплик учитываются раздельно. Недоступные sensors явно null. Timer workload моделирует ограниченный обслуживающий ресурс, CPU transfer обязателен; production выводы запрещены.

## 3. Pilot и параметры

Pilot IDs 1001–1003: E01,E03,E05a,E07,E11 для G4 плюс компонентная calibration. Отдельные данные, без confirmatory significance. Основная серия **default-only**: τ/β/ε по algorithms, никакого поиска 12 комбинаций и выбора удачного config. Pilot выбирает техническую feasibility, warmup, точность/n, E09 rates и budget; не выбирает победившую формулу.

При непригодности H1 (менее 1000 отправок в 5 s, нет измеримого transient или floor outcomes) зарегистрировать проблему. Изменение primary outcome/window/load допускается только как явная новая версия протокола до main, с объяснением selection bias; нельзя сохранить видимость заранее независимой гипотезы. Не заменять негативный результат pilot утверждением об эффективности.

Если впоследствии нужен tuning, отдельная новая серия с конечными списками и отдельными seeds. Matched DAE/no_age не настраиваются независимо. Protocol 2 не требует tuned результатов.

## 4. Warmup, drain и повторы

Каждый run начинает fresh router/replicas: 30 s при α=.3 для соединений, затем 60 s при начальной нагрузке сценария. E04/E07 начинают с заданной неоднородности. Последние три 10 s bins проверяются по goodput/median; variation>5% в pilot → единый warmup180 s для всей серии до freeze. Проверять также visits/completions каждой реплики: прошедшее время не доказывает обучение редко выбираемого узла. Состояние между runs не переносится и не сбрасывается на measurement boundary.

Drain5 s после конца поступлений (client timeout2.5 s), затем accounting. Не обрезать хвосты; незавершённое drain — invalid с сохранением данных. Cooldown30 s, дополнительный startup отдельно. Длительности по scenarios.

Техническое определение variation: для трёх последних10s warmup send cohorts вычислить Δ=(max−min)/median трёх значений, отдельно для successful cohort goodput и success full-call p50. Значение>.05 запускает правило180s выше; missing median/zero denominator даёт UNKNOWN, не PASS. Это определение записано до staged diagnostic27.10 в analysis-policy.json SHA2d62bb5e08b09791b868fbb0196f3e6b281318489a66bdb55d06c15ce346f8ba; [evidence](../development/t16-equal-direct-verification.md). Проверка двух direct runs не заменяет warmup/visits assessment всех pilot policies/scenarios. Не усреднять p99 bins и не считать bins независимыми runs.

S1/S4a n=10; по pilot выбрать n=20, если ожидаемый half-width log-ratio H2 превышает log(1.025) или half-width violations difference H1/H3>.005. Метод прогноза ширины и неопределённость самого pilot фиксируются. 10k bootstrap resamples не увеличивают число независимых blocks. Если даже n20 недостаточно — outcome может быть inconclusive; увеличение бюджета только до main, не последовательный добор до значимости. Для whole-run success p99 желательно ≥10000 successes/run; H1 доля использует все исходы и свой минимум отправок, не требует 10000 successes за 5 s.

## 5. Pairing и порядок

Единица повторения — полный run, блок объединяет сравниваемые методы с одинаковым workload/fault seed и cell. Fresh state, serial runs, random balanced order. Variant и default того же contrast включены в один order schedule, хотя за отчётность отвечают разные T-задачи. Одинаковый seed не гарантирует одинаковых concurrent schedules. Детерминированный core разнообразит routing/system noise, не intrinsic demand; это ограничение переносимости.

## 6. Invalid и предохранение от selection bias

Invalid: missing raw, schema/accounting violation, fault not applied, dirty/unknown build, неверный workload, generator dropped_iterations>0, achieved send rate вне ±1% overall или ±5% в 5 s окне без зарегистрированной stage boundary. Сохранять причину и весь attempted block; при внешнем системном сбое повторять whole block новым run_id.

Не повторять до «хорошего» исхода: после двух consecutive invalid попыток одной cell/block остановить зависимую серию, диагностировать. Если drops вызваны длинными ответами конкретной policy, это ограничение испытательного диапазона; сохранить policy-dependent failure rate и не делать confirmatory вывод по отобранным удачным runs. Увеличение VU/config после freeze требует нового зарегистрированного набора, а не продолжения прежнего.

SUT errors/queue_full/high latency/overload сами по себе не invalid. Не удалять outliers по результату. Часы: обнаруженный clock step>1 ms invalid для full-call inference; sampling monitor не доказывает отсутствие всех меньших/межвыборочных steps. H2 gate отдельно по native clock.

## 7. Freeze и анализ

T19 проверяет H1/H2/H3 windows/guards, precision, matrices/repeats, source/adapter versions, order, seeds, exclusions и full runtime/storage budget. Freeze предшествует main. После seal raw неизменяемы, Python анализирует по [statistical-analysis](statistical-analysis.md). Публиковать errors/violations/offered/goodput/invalid вместе с tails, class-conditioned E11 и все отрицательные результаты.
