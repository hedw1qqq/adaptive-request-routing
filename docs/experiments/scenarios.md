# Сценарии и обязательная матрица — protocol 2

**Область:** ниже сохранён protocol 2. Для новой темы предложено [P2-HTTP-1](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md): другой будущий объём, инженерный G1 и обязательные независимые C-age/C-Peak, ещё без runtime/freeze. Старые H1–H5, численные правила и зарегистрированные/raw артефакты не переименовываются. Новый план не исполняется существующим CLI автоматически.

Время t=0 — measurement после warmup. α=λ/C_ref здорового homogeneous delay-профиля. Фактические fault application intervals сохраняются. Таблица описывает сценарии, а **таблица серий ниже определяет, какие политики и повторы обязательны**; полного A01–A07×E01–E09 больше нет.

| ID | Поступления / measurement | Реплики и событие |
|---|---|---|
| E01 | α=.5, 300 s | Homogeneous deterministic 10 ms, steady контроль H2 |
| E02 | Ramp .2→1.1, 420 s | Постепенный рост без fault |
| E03 | .4 до 60 s; 1.1 до 90 s; .4 до 300 s | Всплеск и clearing backlog |
| E04 | α=.5, 300 s | Multipliers [1,1,2,4] с warmup; неоднородность |
| E05a | α=.7, 300 s | Replica 4: ×5 в t=60, ×1 в t=180; H1/H3 |
| E05b | α=.5, 300 s | Replicas 3,4: ×5 в 60, ×1 в 180 |
| E06a | Короткий correctness timeline, не scientific cell | injected data 500 + readyz 503, затем восстановление; общий health |
| E06b | α=.5, 300 s | Реальный stop replica 4 в 60, start в 120; failure/recovery |
| E07 | α=.5, 360 s | Replica 4 ×5 уже при warmup; восстановление в 120 без health reset |
| E08 | .3/.9, стадии по 30 s, 480 s | 8 периодов; lag/oscillation |
| E09 | Три отдельных 300 s runs: α=.8,1,1.2 | Насыщение; пилотное правило сетки ниже |
| E10 | Отдельный overhead protocol | Полный Select/Complete, fast endpoints, observer on/off |
| E11 | E05a timeline, 300 s | .95×5 ms+.05×105 ms, mean 10 ms; негативный age-контроль |
| E11b | E05a timeline, 300 s | .95×6 ms+.05×86 ms, mean 10 ms; без встроенного превышения SLO |

N=4, c=4, Q=64, если явно не сказано иное. k6 pacing не называется Poisson. Не менять λ автоматически при деградации. E11 уже имеет 5% intrinsic service durations выше L=100 ms; это объясняется отдельно от queue-induced violations. Work class используется только в offline analysis. Все параметры попадают в resolved config.

## Политики и обязательные серии

G4 = p2c_lif/default, p2c_peak_ewma/default, p2c_dae/default, p2c_dae/no_age.
G3 = первые три из G4 (без no_age). Алгоритмы A01–A07 остаются обязательными к реализации, но охват различается.

| Серия | Явные cells | Методы / повторы | Valid runs при основном n=10 |
|---|---|---|---:|
| S1 primary и основные контроли | E01,E03,E04,E05a,E07,E11 | G4 × n=10 | 240 |
| S2 вторичные динамические режимы | E02,E08,E05b,E06b | G3 ×5 | 60 |
| S3 saturation | Три E09 rates | G3 ×5 | 45 |
| S4a перенос age на Peak | E05a,E07,E11 | Peak/with_age ×10; пары с Peak/default из S1 | 30 |
| S4b slow-timescale | E07,E08 | DAE/single ×5; default comparator из S1/S2, первые 5 matching blocks | 10 |
| S4c exploration | E07 | DAE/no_explore и Peak/no_explore ×5; matching defaults из S1 | 10 |
| S5a простые ориентиры | E01,E05a | RR,Random,full LIF ×3 | 18 |
| S5b EWMA ориентир | E01,E05a | EWMA ×5 | 10 |
| S6 CPU transfer | E01,E05a | G3 ×5; отдельная C_ref | 30 |
| S7 SLO-feasible mixture | E11b | G3 ×5 | 15 |
| **Всего workload runs** | Уникальные config/scenario/block | Без повторного счёта reused comparators | **468** |

S1 включает H1/H2/H3, отдельная полная H1 ablation уже в S1 и не запускается повторно в T21. При выборе n=20 по pilot S1=480 и S4a=60, остальные ряды неизменны: **738** workload runs. Для S4a использовать те же n блоков, чтобы parity main comparisons сохранилась. Серии с 3/5 повторами описательные, без confirmatory claims.

Номера блока совпадают между всеми compare methods соответствующей cell, order рандомизирован и сбалансирован. Method variants из S4 должны быть включены в общий frozen order schedule своей cell, а не запускаться отдельным неизменным хвостом после всех defaults. T20/T21 обозначают ответственность за coverage/analysis, не хронологическое разбиение paired blocks.

## E10 и дополнительные бюджеты

Microbench: N∈{4,32,128}, concurrency∈{1,64}, G3, 10 repeats каждого сочетания. Сохранять elapsed/op, CPU/op, alloc/B/op, lock wait; complete входит в цикл. H5 относится к N=4,c=64. Это 180 benchmark samples, **не 180 пятиминутных workload runs**.

Fast HTTP: N=4, concurrency=64, G3, observations on/off, 10 paired repeats, measurement 30 s на run: 60 коротких runs. Lean accounting для P2C-LIF отдельным microbench показывает стоимость общего pending tracking. Нельзя считать общий для всех instrumentation бесплатным для продукта.

Точная граница lean control — [ADR0065](../adr/0065-lean-accounting-control.md): full/lean static P2C-LIF, одинаковый harness, исключён целиком pending tracking path с node validation/oldest-age diagnostics. Разность включает allocation/GC effects и не является изолированной ценой list operations или H5. Source версии не смешивать; plan/collector/repeats этого дополнительного контроля фиксировать отдельно до измерений.

[ADR0066](../adr/0066-accounting-collection-and-v08.md) фиксирует accounting plan:12cells×10blocks=120separate-process samples, пары full/lean соседние внутри block с чередованием первого control и balanced5/5 order. Это дополнение к180G3 samples; workload S1–S7 не меняется. Functional1block/1x и pilot1–3blocks раздельны; наличие сформированного formal plan не означает выполнение или согласование основного бюджета.

E06a/all-down/cancellation обязательны как функциональные тесты T18; их данные не research results. Масштабирование workload N=2/8 отложено и не блокирует приёмку protocol 2. При добавлении — новый зарегистрированный budget, не скрытая обязательная серия.

## Пилот, остановка и бюджет времени

До main pilot проверяет E09: если сетка .8/1/1.2 не охватывает onset насыщения (plateau goodput или error>5% на двух проверенных соседних pilot rates), расширить **pilot sweep**, затем выбрать три main rates вокруг установленной границы и зафиксировать их до freeze. Не выдавать α=1 за физическую capacity. Если граница недостижима из-за генератора, ограничить выводы и пересогласовать E09 до main.

Окончательная сетка передаётся planner через registered config, с pilot selection record и проверенными SHA256 исходных файлов по [configurations](configurations.md). Предварительный budget override не регистрирует rates. Замена трёх значений сохраняет45 jobs S3 и общие468/738 jobs; rates входят в cell/plan keys и frozen artifacts T19. Выбор onset отдельно проверяется по данным T16.

Для S1–S7 при n=10 measurement=41.5833 h. При 90 s warmup+5 s drain+30 s cooldown на каждый из 468 runs добавляется 16.25 h: **57.8333 h** (57 h 50 min), без startup, invalid repeats, pilot/calibration и E10. При n=20: measurement=64.9167 h, дополнительные фазы=25.625 h, всего **90.5417 h**. Это арифметический план, не замер runtime; runner проверяет его независимо. E10 fast HTTP добавляет 0.5 h measurement плюс свои warmup/startup; benchmark timings задаются до запуска.

Основной профиль default-only. Ресурсы, storage, pilot/calibration/E10 budget отдельно выводятся runner plan в T19; отсутствие числа для непроведённой калибровки не означает нулевую стоимость. Нельзя выбирать сокращения по итоговому ranking.

T25 independent reproduction дополнительно: E01/E05a/E07, G4, по3 paired blocks =36 runs; не входят в468/738 и не дополняют confirmatory sample. Полный анализ исходного архива воспроизводится целиком. Ресурсы reproduction включить в общий runner plan T19.
