# Статистический план — protocol 2

**Область:** ниже сохранён protocol 2. Для новой темы предложено [P2-HTTP-1](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md): другой будущий объём, основной инженерный G1 и обязательные независимые C-age/C-Peak, ещё без runtime/freeze. Старые H1–H5, численные правила и зарегистрированные/raw артефакты не переименовываются. Новый план не исполняется существующим CLI автоматически.

Независимая единица — полный run; paired block объединяет методы одной cell с одним workload/fault seed. Requests внутри run не независимы. H1/H2 сравнивают DAE/no_age, H3 DAE/Peak; не смешивать знаменатели contrasts.

## Предобработка и эффекты

Проверить manifest/schema/hash, unique IDs, raw completeness, precision gates, cohort и invalid log до ranking. Warmup/measurement/drain разделять по client send time; drain добирает все исходы измерительной cohort. Success/error отдельно; violations включают оба. Не усреднять оконные p99, не winsorize, не pool независимые runs в одну якобы независимую request sample.

H1: d_b=v_DAE,b−v_noage,b в [t0,t0+5 s). H3: d_b=v_DAE,b−v_Peak,b в [t0,t0+60 s). Effect=mean по paired blocks; goodput ratio geometric по тем же окнам, error difference arithmetic. H2: d_b=log(q99_native_DAE,b/q99_native_noage,b), effect=exp(mean d_b) по всему measurement E01. Для нулевого q/goodput ratio null; не заменять произвольной константой и не считать gate пройденным. При empty successes H2 не принимается.

## Bootstrap и семейство

10000 resamples **целых paired blocks**, seed91001, percentile bounds. Графики: двусторонние 95% CI; решения H1–H3: односторонние 98.333…% bounds (α=.05/3). Все superiority/non-inferiority и guards внутри одной гипотезы должны пройти вместе (intersection-union); дополнительный Bonferroni внутри пересечения не нужен. Family coverage зависит от качества отдельных bootstrap bounds: малое n ограничивает точность, percentile bootstrap не обеспечивает точную finite-sample гарантию.

Вычислительная конвенция T17, зафиксированная до scientific series: empirical inverse CDF/nearest-rank по bootstrap distribution без linear interpolation. Ranks считаются точно как ceil(B·p) для p=1/40,39/40 и1/60,59/60. Один и тот же resampled block-index vector используется для всех endpoints; порядок input blocks канонизируется по ID. Missing block effect не исключается автоматически: весь соответствующий endpoint остаётся unavailable, а список blocks/причин сохраняется. [Analysis contract](../architecture/analysis-plan.md).

Точки отдельных runs и paired effects обязательны. 10000 resamples — вычислительная точность, не 10000 повторов. S2–S7/H4/H5 exploratory, кроме reused S1 data для H1–H3; 3/5 повторов дают описательные effects/CI без confirmatory significance. Не добавлять p-values/multiple comparisons постфактум. Отдельные request-level uncertainty estimates допустимы только как exploratory moving-block analysis с pilot-defined window.

V09 по [ADR0048](../adr/0048-secondary-analysis-figures.md) использует весь measurement каждой cell: mean paired SLO/error fraction differences, geometric mean paired full-call-success-p99/goodput ratios. Это отдельные exploratory endpoints, не переопределение H1/H2/H3. Canonical seed/config/load/phase/plan/template/order-stratum agreement и whole observed attempt обязательны; допускается только зарегистрированная policy delta. S1/no_age и S4a используют nominal n10/20; S4b/c — первые5matching blocks. Missing nominal block запрещает subset estimate/CI; missing endpoint не удаляет block из других outcomes. Shared block-index draws/95%percentile CI повторяют общий engine, без primary decision/family-bounds claims. Default comparators переиспользуются, не удваивают число workload runs. V06 — per-run descriptive points, без pooling p99 или утверждения, что α=1 является onset.

## Точность: разные интервалы, разные выводы

Для H2 используется только native HTTP exchange duration (sending+waiting+receiving), finite float ms → integer ns без предварительного округления в целые ms. До freeze документировать подтверждённую погрешность/quantization bound δ_native по источнику часов, conversion tests и валидации измерительной цепочки. Gate: δ_native≤min(0.05 ms, .005·min(q99_native_DAE,pilot,q99_native_noage,pilot) в E01 α=.5). Это **требование**, не утверждение о уже достигнутой точности k6. Если bound нельзя обосновать, H2=measurement-limited; clock resolution сама по себе не доказательство absolute accuracy.

В каждом H2 paired block дополнительно вычислить conservative log ratio (q_DAE+δ_native)/(q_noage−δ_native), затем bootstrap. Denominator≤0 → measurement-limited. H2 требует upper bound<1.05 и для nominal, и для conservative variant. Нельзя использовать прежнюю ±1 ms поправку Date.now для native метрики или переносить native precision на full-call.

Для H1/H3 полный call сохраняет ±1 ms quantization sensitivity: success с |duration−100 ms|≤1 ms в DAE считать violation, в comparator — соблюдением; остальные outcomes по обычному правилу, ошибки всегда violations. Оба анализа должны пройти. Систематические wall-clock steps/slew контролируются отдельно и не «покрываются» quantization bound. Actual fault interval≤10 ms; повторить contrast для t0 на левой/правой границах интервала и пометить результат boundary-sensitive, если решение меняется. Это sensitivity, а не доказательство по всем возможным смещениям.

Рядом с H2 обязательно full-call p99/violations/errors и k6 blocked/connect timings; отсутствие ухудшения native duration не доказывает end-to-end non-inferiority. Full-call companions описательные и не заменяют H2, не превращаются в дополнительный произвольный confirmatory gate.

## Повторы и точность выводов

S1/S4a: n10 либо n20, решение только по pilot согласно methodology. До freeze сохранить оценку expected interval width и ограничение трёх pilot blocks. Если CI широки даже при n20, вывод inconclusive; последовательный добор до значимости запрещён. Сохранить nominal n, valid n, invalid attempts и seeds. Отсутствие значимости не означает эквивалентность.

Практический порог .005 violations difference оценивается отдельно по [hypotheses](../research/hypotheses.md): не путать статистический эффект с practically useful. Для H2 практическая граница уже встроена в 1.05. Сравнение DAE/Peak по всему набору secondary cells описательное, не расширяет семейство H1–H3 скрыто.

## Переходы и интерпретация

Per-run timelines выровнять по фактическому событию с uncertainty. Fixed supplementary windows [0,1),[1,5),[5,60) объясняют H1/H3; pointwise CI не simultaneous confidence band. Operational stabilization по metrics, отдельно качество плато и первая age-induced decision. При bad/unstable reference не выдавать «быструю адаптацию» за успех. Censoring показать для всех runs; не усреднять только успешно стабилизировавшиеся.

Любой вывод содержит: workload/host, exact algorithm+variant, contrast, окно, effect/CI, guards, valid/invalid counts и альтернативное объяснение. Negative long-job control и стоимость входят в вывод даже при успешной H1.

Уточнение reference: [ADR0002](../adr/0002-clock-and-epoch-implementation.md); reference каждой политики — минимальная positive finite per-run native p99 по трём валидным pilot blocks 1001–1003, не Peak. При missing/nonpositive reference gate не пройден.
