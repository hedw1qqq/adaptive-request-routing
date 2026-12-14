# P2-HTTP-1 — минимальный план проверки HTTP-маршрутизатора

**История: редакция1 заменена30.11.2026 [редакцией2](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md).** Ниже сохранены прежние98runs и описательный статус DAE; это не текущая обязательная программа.

Версия 1, 04.11.2026. **Проект до freeze; не executable config и не проведённая серия.** Основание: [ADR0068](../adr/0068-http-router-thesis-scope.md). Существующие protocol2 raw/registrations и H1–H5 сохраняют исходный смысл. План сокращает будущий объём, но не переименовывает прошлые данные. Известный exploratory pilot раскрыт в [аудите](../development/http-router-topic-audit-20261104.md).

## Основная цель и правило G1

Основная политика заранее выбрана: **P2C-LIF/default**; контроль **Round Robin/default**. Причина: адаптация по локальному in-flight, постоянная стоимость выбора, отсутствие подбираемых EWMA-параметров. Выбор относится к будущей независимой серии; он не выдаётся за preregistration до всех прежних пилотов. Другие политики не могут заменить основной контраст по итоговому ranking.

G1: сценарий B, первые **60 s после фактического применения ×5**, client-send cohort `[t0,t0+60s)`. Для блока b: `d_b = violation_P2C-LIF − violation_RR`. Нарушение: любая ошибка либо корректный ответ с full-call duration >100 ms. Дополнительно отдельно публиковать late-success fraction, чтобы отличать задержку от ошибок. Эффект — средняя парная разность по 10 независимым блокам; ошибки и goodput из той же cohort.

Критерий достижения количественной цели: верхняя односторонняя 95% граница d <0, точечное снижение не менее **0.005** (0.5 процентного пункта), нижняя односторонняя 95% граница отношения goodput ≥.98 и верхняя граница разности ошибок ≤.005. Все условия вместе; один основной контраст, дополнительные результаты exploratory. Practical threshold — проектное решение, не норма кафедры. Обычный двусторонний 95% CI также показывается. Малый эффект, широкий CI или непрошедшая метрология не равны успеху. Непройденный G1 означает «снижение в заявленных условиях не подтверждено» даже при выигрыше DAE/Peak в другом месте.

## Общие параметры и калибровка

N=4, workers=4, FIFO Q=64, homogeneous delay 10 ms, SLO=100 ms, upstream deadline=2 s, client=2.5 s; единые health, transport, accounting и observer settings. Политики используют default protocol2 параметры, DAE/no_age различаются только β=.5/0. Настройка формулы по этому набору запрещена. Результаты относятся к timer-модели и одному router; CPU/production перенос не обещается.

До регистрации: прямые sweep каждой реплики, затем четырёх параллельно; три независимых наблюдения на границе, уточнение pass/fail ≤5%. Определение C4 (= прежний здоровый C_ref): goodput/offered≥.99, error≤.01, successful full-call p99≤100 ms во всех трёх повторах. Отдельно тем же правилом измерить C3 для трёх здоровых реплик: нельзя молча взять .75 C4. Capacity остаётся SLO-reference, не универсальной пропускной способностью. No-op generator и router должны выдерживать 1.5×максимальную планируемую λ без drops/router_overload с подтверждёнными actual rates; ресурсы и instrumentation фиксированы.

800/900/1000 RPS — **кандидаты калибровки**, не обещание достигнутой мощности. Для C выбрать максимальное из этих значений, удовлетворяющее λ≤.8 C3. Если ни одно не проходит, выбрать `floor(.8 C3)` и явно объяснить отклонение до freeze; не запускать заведомо перегруженный «контроль со свободной мощностью». Для E выбрать `floor(.95 C3)`; мощности оставшихся реплик и реальные очереди показать отдельно. Одинаковую λ держать для всех методов cell, без перенормировки после fault. При совпадении после округления C/E пилот должен признать отсутствие различимого диапазона до регистрации.

Warmup: существующие 30 s при .3 C4 плюс 60 s на начальной λ; правило повышения до 180 s по variation/visits из methodology сохраняется. Drain ≥5 s и закрытие всех отправленных запросов, cooldown30 s, fresh processes/state на каждый run. Нельзя обнулять EWMA на measurement boundary. Delay-модель — управляемый ресурс, не эмуляция GC или реального сервиса.

## Матрица

G4 = P2C-LIF, Peak EWMA, DAE, DAE-no-age. Все variants default, кроме явно названного no_age. Число повторений — независимые blocks, а не окна или запросы.

| ID / роль | Measurement и воздействие | Методы / blocks | Runs |
|---|---|---|---:|
| A: стабильный контроль | 180 s, .5 C4, без fault | G4 + RR ×3 | 15 |
| B: основной G1 | E05a:300 s, .7 C4, replica4 ×5 в60 s, ×1 в180 s | RR + P2C-LIF ×10 | 20 |
| B: age/full-policy анализ | Тот же B, первые5 блоков основной серии | DAE + no_age + Peak ×5; P2C-LIF уже есть | 15 |
| C: скрытый полный фриз | 180 s, λ по C3; replica4 paused в60 s на1.25 s | RR,LIF,P2C-LIF,Peak,DAE,no_age ×3 | 18 |
| D: локальные долгие операции | 180 s, λ как C; replica4 получает периодические long jobs по правилу ниже | G4 ×3 | 12 |
| E: риск отвода возле насыщения | Тот же D, λ=floor(.95 C3) | G4 ×3 | 12 |
| F: изменяющаяся интенсивность | 180 s: .3 C4 30 s → .7 C4 30 s → .3 C4 30 s →1.1 C4 15 s → .3 C4 75 s; без fault | RR,P2C-LIF ×3 | 6 |
| **Всего** | Повторно используемые P2C-LIF B не считаются дважды | | **98** |

B/blocks1–5 содержат все пять методов в общем balanced randomized order; blocks6–10 только основной контраст. Сравнение DAE с P2C-LIF использует только первые пять пар, а не десять против пяти. N=10 основного контраста сохраняется. Basic Random/EWMA остаются реализованными и тестируемыми, но не расширяют обязательную нагрузочную матрицу.

B сохраняет семантику E05a: multiplier считывается при старте job. Уже выполняющаяся работа не пересчитывается задним числом; actual admin ACK и фактическое применение на job — разные события. Это ступень параметра обслуживания, а не остановка running jobs.

Measurement: `35×300 + 63×180 = 21840 s` (6 h 4 min). При warmup90+drain5+cooldown30: ещё12250 s, всего **9 h 28 min 10 s** без startup, calibration, pilot, overhead, reproduction и invalid repeats. При warmup180: **11 h 55 min 10 s**. Это расчёт бюджета, не runtime measurement и не разрешение запуска. Если до freeze нужен n20, добавляются20 runs только RR/P2C-LIF B; новый общий budget фиксируется отдельной ревизией, а не набирается до значимости.

## C: семантика фриза и ранние окна

Фриз останавливает полезную обработку **уже выполняющихся и новых пользовательских запросов** replica4; оставшееся время обслуживания не расходуется. Worker slots остаются заняты, новые задания ожидают bounded FIFO. Внешние deadlines/cancellation продолжают действовать. Готовность `/readyz` и admin отвечают успешно; процесс целиком не останавливается. Подмена multiplier, 5xx или Docker stop не соответствует C.

Сохранить freeze/resume actual acknowledgement intervals и их погрешность, started-before-freeze IDs, worker gate observations. Health единый: успешная readyz не отменяет passive failure logic. При таймаутах router вправе снять реплику после обычного порога — это измеряемое следствие, не повод отключать health только для C. 1.25 s короче2 s, но очередь может породить deadlines.

Окна фиксируются до данных: `[0,1)`, `[0,2)`, `[1,2)` s от actual freeze, полное `[0,5)` и recovery `[1.25,6.25)`; первые два обязательны в отчёте. Показывать counts, SLO/errors, successful p95/p99, shares и in-flight. При малой success sample p99 остаётся нестабильной описательной оценкой, не primary. Использовать исходные send timestamps, не готовые5s bins и не completion cohorts. 100ms графики допускаются как диагностика, без тестирования каждого bin. Precision gate actual event≤10ms и консервативное смещение границ остаются обязательными для временных утверждений.

## D/E: сопоставимость длинных запросов

Предлагаемая fixture: для каждого **глобального measurement work_index j**, до выбора реплики, задаётся потенциальный long признак `(j+offset_seed) mod 1000 < 5`, offset_seed одинаков во всех политиках paired block. На replica4 такие задания занимают200 ms вместо10 ms; другие запросы и три других узла —10 ms. Warmup здоровый, j=0 на первом measurement запросе; этот отдельный индекс нужно явно связать с существующим work_index, не сбрасывая чужую identity. Это повторяющиеся редкие операции, а не замедление всех работ. Правило, порог, длительность и offset seed замораживаются до runs; workload class/fault mask политике недоступны. Сам класс запроса в нынешнем HTTP v1 не переопределять скрыто.

У всех политик одинаков **потенциальный** набор long IDs, но actual число попавших на replica4 зависит от маршрутизации. Это часть эффекта политики; выравнивать actual long counts изменением seed или отбором запросов нельзя. Логировать eligible IDs, assigned-to-replica4, started, completed/cancelled и service demand/time. Основные системные показатели считать по всем sends; условные срезы по exposure/реплике описательные, поскольку выбор replica — следствие policy. При необходимости изолировать одинаковый физический эффект — отдельный fixed-target replay, не замена системному сравнению. D/E нарочно проверяют потенциально вредный возрастной штраф; точную величину200ms не выбирать по ranking.

## Статистика, seeds и gates

Pilot: ids1001–1003, отдельный каталог. Main: blocks1–10 для G1,1–5 для age B,1–3 для остальных; для каждого cell сохранить таблицу workload/fault/routing/observation/order seeds с SHA до запуска. Одинаковый seed не гарантирует одинакового concurrent schedule. Использовать deterministic balanced order, fresh state, serial runs и контроль host background work. Старый pilot не включать в n.

G1: 10000 bootstrap resamples **целых paired blocks**, seed91001; shared resampling indices для d/error/log-goodput-ratio; nearest-rank bounds. Для односторонних95% — ranks ceil(.05 B) / ceil(.95 B); нынешний `analysis/bootstrap.py` возвращает95% two-sided и98.333% family bounds, поэтому новый G1 adapter нужен, нельзя переименовать существующее поле. При нулевом goodput или missing block endpoint unavailable. Не считать тысячи requests независимыми повторениями. До freeze pilot оценивает ожидаемую half-width d: ориентир≤.005; n10 не гарантирует её. Если n10 недостаточно — заранее пересогласовать бюджет/n20 или признать проектируемый вывод описательным, не сохранять confirmatory label.

Для G1 одновременно номинальный и worst-case SLO±1ms анализы и края actual event interval; неизвестная абсолютная точность остаётся неизвестной. Систематические clock errors не покрываются одним ±1ms. Нативный H2 не нужен G1, однако годность full-call измерения и привязки события обязательна. Floor во всех пилотных5s окнах не разрешает растянуть старую H1; G1 использует своё заранее указанное60s окно.

Age B/C/D/E: основной механизм — matched DAE/no_age; Peak — full-policy comparison. Эффекты/95% CI по полным блокам только описательные; при n3 показывать все точки и диапазон, устойчивый вывод о superiority/equivalence не делать. В B n5 также не становится confirmatory H1. Исследовательский вопрос может остаться открытым; универсальная полезность age не является критерием защиты программного результата.

Отклонения качества сохраняют правила protocol2: full raw/schema/hash/identity/accounting, drops0, actual rates, actual fault, source/resources. Errors/overload SUT не повод исключать плохую политику. Все attempts сохраняются; внешняя ошибка ведёт к повтору целого блока, после двух consecutive invalid — остановка зависимой cell. Policy-dependent drops не отбираются как «неудачный шум». Изменение конфигурации после freeze — новый design revision и новая серия.

Goodput=S/T включает поздние успехи; SLO-goodput=`S_≤100ms/T` публиковать отдельно. Throughput по terminal timestamps не смешивать с send cohort. Квантили из всех individual successful durations нужной cohort, без усреднения оконных p99. Errors/timeouts отдельной массой; timeout не latency успешного ответа. Сначала reconciliation, затем joins/analysis; storage hash PASS не scientific PASS.

## Обязательное, дополнительное и отложенное

- Обязательное для количественной цели: calibration/gates, B G1, A stable control, F step/burst/recovery, корректность, raw и повторяемый анализ. A сравнивает адаптивные методы с RR, но при n3 не доказывает non-inferiority; overhead control задан ниже. F проверяет выбранную основную политику против RR; DAE на F можно добавить только как заранее заявленную дополнительную cell.
- Для содержательной оценки DAE в запрошенном объёме: B matched five blocks, C шесть политик, D и E negative controls. Отсутствие обнаруженного эффекта честно оставляет вопрос открытым.
- Минимальный overhead: N4/concurrency64, RR/P2C-LIF/Peak/DAE,5 repeats полных Pick+Complete (=20 samples); отдельный fast HTTP observer on/off только RR и DAE по3 парных repeats (=12 short runs по30 s). Общий pending accounting оценить existing full/lean P2C-LIF по3 парам (=6 samples). Сохранять CPU/request/terminal/success, wall/op, allocations, RSS/GC, lock wait и absolute values. Это engineering characterization, не H5≤1.10. Fast HTTP collector/analysis пока не завершён.
- Полезно при наличии бюджета: CPU transfer, E04 heterogeneous control, один внешний arrival trace, независимые1–2 коротких reproduction blocks. Внешняя форма λ(t) может обосновываться обезличенными timestamp logs с правом использования: фиксировать окно/масштаб/агрегацию заранее и воспроизводить только arrival shape; это не доказательство production realism service demands. Открытая трасса не нужна для основной цели и не выбирается по выигрышу DAE.
- Отложить: полный468/738 набор S1–S7, Peak/with_age, single/no_explore full grids, E08 periodic, несколько N, все180+120 microbench cells,60fast-HTTP runs, H2 fine precision claim и36 обязательных reproduction workloads. Эти обязательства сохраняются только для заявления о выполнении **полного protocol 2**, которое здесь не делается.

Freeze record должен включить design document/hash, commit/config, C3/C4 evidence, выбранные rates, n, все seeds/order, windows/endpoints/thresholds, source/clock/resource gates, total storage/time/repeat budget, перечень deferred claims и новый output root. Прежде нужен [план реализации](../architecture/http-router-study-plan.md). Автоматически запускать старый `plan` и считать его планом98 runs нельзя.
