# План визуализаций и угрозы валидности

Графики строятся только после получения данных. Иллюстративные или искусственные curves нельзя включать в результаты без явной метки. Доступны описательные calibration/functional exports; confirmatory scientific figures/results ещё не получены.

Реализованы общий deterministic SVG/PNG/CSV publisher и11adapters V01–V07/V09–V12 по [ADR0045](../adr/0045-descriptive-figure-artifacts.md), [ADR0046](../adr/0046-raw-event-figure-inputs.md), [ADR0048](../adr/0048-secondary-analysis-figures.md), [ADR0063](../adr/0063-capacity-analysis-adapter.md). [V01 verification](../development/t17-capacity-verification.md), [secondary verification](../development/t17-secondary-verification.md). Synthetic/functional/calibration samples помечены явно. V08 ещё not_implemented; complete eligibility и clean independent reproduction остаются открытыми. V01 не интерполирует onset/C_ref и не объединяет p99; unavailable rows остаются в таблице. V07 unavailable rows остаются таблицей без пустой картинки/marker0; missing nominal blocks не получают subset CI.

| ID | График / таблица | Оси, разбиение и назначение |
|---|---|---|
| V01 | Capacity curves | Offered rps против goodput, p99 и errors; direct/router отдельные panels |
| V02 | Forest plot эффектов | H1/H2 DAE/no_age и H3 DAE/Peak раздельно; interval/window/CI явно подписаны |
| V03 | Transition timelines | Время, offered/actual/goodput, p95/p99, errors; полосы applied faults |
| V04 | Replica heatmap | Время × replica, selection share/inflight/oldest age, одинаковая шкала |
| V05 | Tail ECDF/CCDF | Duration ms в log-scale при необходимости; successes отдельно, error mass указать |
| V06 | Saturation frontier | α, p99, SLO violations, goodput; не маскировать >1 нагрузки |
| V07 | Recovery plot | Время до стабилизации, censor markers и unstable_reference fraction |
| V08 | Overhead | N/concurrency против ns/op, CPU/request, B/op, lock wait; сеть отдельно |
| V09 | Ablation | Full/no-age/single/no-explore/Peak+age; matched params и exploratory статус |
| V10 | Per-run distribution | Все независимые точки, медианы; никаких bar-only диаграмм без разброса |
| V11 | Validity table | Planned/valid/invalid runs, причины, drops, missing events |
| V12 | Evidence matrix | Гипотеза → scenario → artifacts → эффект → решение |

V06 показывает точки отдельных runs по intended α из canonical E09 grid, а не warmup start rate. Actual measurement rps/C_ref, registration/source metadata и per-rate n сохранены в CSV; одинаковое округление разных α не объединяет cells. Onset не оценивается автоматически. V09 whole-measurement effects — отдельные paired blocks и exploratory95%CI только при полном nominal sample; full-call p99/goodput ratios и fraction differences имеют разные units. Они не заменяют H1/H2/H3 или их fixed primary windows.

На каждой фигуре: profile, algorithm exact ID/config hash, α/C_ref, N, units, n independent runs, что означает CI, reference event. Не использовать двойную ось, скрывающую ошибочные ответы за улучшением latency. Публикационные таблицы получают значения из analysis artifacts, без ручной подгонки. Палитра различима при дальтонизме, методы имеют также line styles; подпись читаема в чёрно-белой печати.

## Угрозы внутренней валидности

- Bottleneck генератора снижает offered load: rate tracking, drops и fast-endpoint calibration.
- Накладные расходы proxy/instrumentation: direct/forwarding/microbench и observations on/off.
- Неполные completion samples: failures и pending age логируются; main outcome включает SLO failures.
- Изменение intrinsic работы между политиками: seed+work_index, общий workload, pairing.
- Перенос estimator/connection state: fresh run и общий warmup.
- Порядок, CPU throttling, фоновые процессы: random blocks и resource traces.
- Неверное время fault: planned/send/ack timestamps и uncertainty band.

## Внешняя и конструктная валидность

Timer workers моделируют конечный обслуживающий ресурс, но не CPU caches/GC/реальный I/O; обязательна CPU sensitivity. Один router не воспроизводит distributed herd behavior. Homogeneous JSON requests не представляют streaming, affinity, stateful replication и multi-region. Pacing k6 не эквивалентен произвольному реальному arrival process. SLO=100 ms выбран исследователем; sensitivity с 50/200 ms можно пересчитать из тех же raw данных и пометить secondary.

Клиентский in-flight — не серверная queue length. Возраст oldest — не residual service time. Затухающий score — не доказанный предиктор latency. Capacity C_ref зависит от выбранного SLO и hardware. Goodput improvements при намеренном отказе большого числа запросов отвергаются guardrails.

## Статистическая валидность

Requests внутри run зависимы; resampling по blocks. Tuning и confirmatory seeds раздельны; multiple contrasts явно ограничены. Малое n и редкие tails ведут к широким CI. Неподтверждение гипотезы не доказывает нулевой эффект. Все эти ограничения должны войти в главу результатов, а не остаться только в документации стенда.

V03 включает ранние окна0–1/1–5/5–60s и conditional first age-induced decision; missing projection не заменяется planned timestamp. V04 использует all-receipt counters и отдельно sampled candidates, не counterfactual full-trajectory эффект. V05 ECDF/CCDF сохраняет class-conditioned successful full-call latency и error mass. Дополнительные V05 physical panels по [ADR0049](../adr/0049-physical-class-diagnostics.md) показывают class queue p99, long cohort service-time share и client outcomes рядом с nominal requested-service exposure. Каждая точка — run, n указан; non-started/unknown stages не заменены0, time-window utilization/CPU cost не заявлены. V08 включает native cost/lean accounting; V12 должен различать measurement-limited, inconclusive и practically small после реализации eligibility.
