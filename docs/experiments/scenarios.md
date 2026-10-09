# Сценарии нагрузки и нарушений

Время t=0 — начало measurement после warmup. α=λ/C_ref, C_ref получена независимо по [methodology.md](methodology.md). Границы стадий считаются по времени отправки клиента; все planned и фактически applied события сохраняются. Все A01–A07 участвуют в core E01–E09.

| ID | Поступления и длительность | Реплики / события | Что проверяется |
|---|---|---|---|
| E01 | По отдельному 300 s run при α=0.3,0.5,0.7 | Homogeneous, mean 10 ms | Стационарный контроль, H2 |
| E02 | 420 s, линейный рост α=0.2→1.1 | Без faults | Tracking при росте, onset overload |
| E03 | 300 s: 0–60 α=.4; 60–90 α=1.1; 90–300 α=.4 | Без faults | Всплеск и clearing backlog |
| E04 | 300 s при α=.5 и .7 в разных runs | Весь run multipliers [1,1,2,4] | Неравная производительность |
| E05a | 300 s, α=.7 | t=60 replica 4 multiplier 1→5; t=180 →1 | Ступенчатая деградация одной, H1/H3 |
| E05b | 300 s, α=.5 | t=60 replicas 3,4: 1→5; t=180 →1 | Деградация нескольких без преднамеренного общего overload |
| E06a | 300 s, α=.5 | t=60 replica 4 fail_probability=1/available=false; t=120 restore | Быстрые ошибки, health detection |
| E06b | 300 s, α=.5 | t=60 stop replica 4; t=120 start | Настоящая недоступность процесса и startup |
| E07 | 360 s, α=.5 | Replica 4 multiplier=5 с warmup; t=120 →1 | Обнаружение latency-only восстановления без health reset |
| E08 | 480 s; каждые 30 s α чередуется .3/.9, всего 8 периодов | Без faults | Фазовое запаздывание и колебания |
| E09 | Независимые 300 s runs α=.8,.9,1.0,1.1,1.2 | Homogeneous | Граница насыщения, потери и backpressure |
| E10 | Отдельные microbench и fast-endpoint runs | N=2,4,8,32,128; concurrency=1,8,64,256 | Стоимость Select/Complete и транспорта |
| E11 | Повтор E01 α=.5 и E05a с mixture 95%×5 ms +5%×105 ms | Средняя intrinsic длительность 10 ms | Негативный контроль pending age |

В E06a flag unavailable одновременно заставляет readyz возвращать 503, а data — 500/injected_failure: это явный fault-mode, отдельный от queue_full. Период отказа задаётся runner; время детекции health policy анализируется отдельно. E06b учитывает lag команды start до readiness. Выключение одной из четырёх реплик при α=.5 не гарантирует соблюдения SLO, но оставляет запас исходной мощности в идеализированной модели.

Нагрузочные скачки реализуются stages arrival-rate executor с кусочно-постоянной интенсивностью; E02 — ramping arrival. k6 pacing не объявляется пуассоновским потоком. Строго Poisson arrivals потребовали бы отдельной реализации/валидации и не являются core-требованием. E08 использует прямоугольную периодичность; сглаженная/синусоидальная форма — только дополнительный протокол.

## Обязательные дополнительные серии

1. E11 включает обе указанные cells для всех A01–A07, по 10 blocks. Абляции DAE-no-age, DAE-single, DAE-no-explore выполняются на E05a, E07, E08 и обеих E11 cells (10 blocks). Для no-explore показать и matching Peak ε=0, чтобы различие wrapper не приписывалось estimator.
2. CPU-профиль: E01 α=.5, E05a и E11 для P2C-LIF, Peak, DAE; 10 blocks, отдельная C_ref. В E05a CPU-профиля multiplier увеличивает фиксированный объём работы, не меняет CPU quotas тайно.
3. Scale sensitivity: N=2/8 на E05a для P2C-LIF, Peak, DAE; 10 blocks. Доля деградирующих узлов — одна из N, указывать изменившуюся долю; не трактовать как чистый N-effect при постоянной доле отказа.
4. Instrumentation on/off на E10; 10 paired repeats, те же binaries кроме настройки observations. Offline microbench отдельно измеряет lean accounting без pending list.

Для E10 microbenchmark цикл должен включать reservation и completion; отдельный Select-only результат не представлять как стоимость полного жизненного цикла. Размеры N=32/128 реализуются lightweight endpoints/state для overhead, не требуют 128 тяжёлых CPU-реплик.

## Бюджет

Core: **18 cells** (E01=3, E02=1, E03=1, E04=2, E05=2, E06=2, E07=1, E08=1, E09=5) ×7×10=1260 valid runs. Measurement составляет 112 h; при warmup 90 s, drain 5 s и cooldown 30 s на run — около **155.75 h** без startup, калибровки и повторов invalid runs. Это расчёт плана, не измеренный runtime. E10/E11, tuning и sensitivity добавляются отдельно. Перед запуском runner выводит точный план и ожидаемый wall time. Если ресурсов мало, согласованно сократить secondary series до preregistration; основное H1/H2/H3 сравнение не урезать постфактум.
