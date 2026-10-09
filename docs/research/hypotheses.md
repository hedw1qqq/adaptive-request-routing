# Гипотезы и правила решения — protocol 2

Все пороги — проектные критерии, а не результаты. Решения [ADR 0001](../adr/0001-audit-revision.md) заменяют исходный протокол commit 05decba. Основной вопрос: даёт ли локальный pending age полезную информацию сверх того же RTT-оценивателя. H1/H2 отвечают причинному вопросу, H3 — сравнению полных политик.

| ID | Утверждение и сравнение | Данные / критерий |
|---|---|---|
| H1 | Pending age снижает ранние последствия деградации: DAE против DAE-no-age | E05a, α=.7, первые **5 s** после фактического применения замедления; верхняя односторонняя граница разности full-call SLO violation fractions <0, goodput lower ratio≥.98, error upper difference≤.005 |
| H2 | Age не ухудшает практически значимо стабильный HTTP exchange | E01 α=.5; DAE против DAE-no-age; верхняя граница p99 native HTTP-duration ratio <1.05, error upper difference≤.005 |
| H3 | Полная DAE превосходит сильный Peak baseline по последствиям деградации | E05a α=.7, первые **60 s** после события; верхняя граница full-call SLO violation difference <0, goodput lower ratio≥.98, error upper difference≤.005 |
| H4 | Вторая EWMA изменяет колебания и recovery | DAE против single на E07/E08; exploratory effect/CI, без обещания большей устойчивости |
| H5 | Накладные расходы DAE ограничены | E10 N=4, concurrency=64; CPU/request ratio относительно Peak≤1.10 с CI и абсолютными значениями, без утечки; exploratory инженерный критерий |

DAE/no_age имеет одинаковые τ_f=.5 s, τ_s=5 s, r0=10 ms, r_min=1 µs, ε=.02, penalties, health, admission и transport. Отличается только β=.5 / 0. Оба профиля используют одинаковые seeds/rules; естественно возникающие различия completions/health являются последствиями выбора. Не настраивать эти варианты независимо. Сравнение с Peak не приписывает эффект исключительно age, поскольку его cold/decay/estimator иные.

**Практический размер:** вместе со статистическим правилом H1/H3 сообщать, превышает ли абсолютная точечная оценка улучшения 0.005 (0.5 процентного пункта). Меньший эффект даже при пройденном CI обозначать «статистически обнаружен, практический порог не достигнут». Практический порог не меняет post hoc решение CI и не обещает пользу на всех workloads.

H2 утверждает non-inferiority только sending+waiting+receiving, **не полного end-to-end вызова**. Gate точности и full-call companions заданы в [metrics](../experiments/metrics.md). Без пройденного gate H2=measurement-limited, никаких замен на router latency. Если companions показывают ухудшение connection/full-call, вывод H2 нельзя выдавать за отсутствие пользовательского ухудшения.

H1/H3 используют ±1 ms worst-case sensitivity полного client-call времени. Имеются фиксированные supplementary окна [0,1), [1,5), [5,60) s; они объясняют механизм, не заменяют primary окно при неуспехе. Минимум 1000 отправок в primary 5 s окне проверяется в пилоте; иначе протокол до freeze требует пересмотра, а окно после результатов не растягивается. Нет требования 10000 successes в этом коротком окне для оценки доли.

Family H1/H2/H3: односторонние bounds 98.333…%, whole paired blocks, intersection-union для guardrails — [statistical-analysis](../experiments/statistical-analysis.md). Если upper bound не прошёл, различать опровержение practically useful claim, неопределённость и ограничение измерения; отсутствие значимости не доказывает равенство.

Контргипотезы: длинный запрос при свободных workers создаёт лишний age penalty; slow EWMA задерживает recovery; batch completions и censoring искажают feedback; ε тратит запросы на плохую реплику. E07/E11, class-conditioned queue metrics и ablations обязательны. ВКР может завершиться отрицательным результатом при корректном дизайне и достаточной точности.
