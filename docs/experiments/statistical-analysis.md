# Статистический план

Единица независимого повторения — полный run; paired block объединяет runs разных алгоритмов с одним workload seed/scenario. Миллионы запросов внутри run не заменяют независимые повторы. Системные benchmarks требуют оценки вариации между запусками [R12](../research/references.md#r12).

## Предобработка

Валидировать manifest/schema/checksums, полноту cohort и уникальность request_id. Зафиксировать список invalid runs с причинами, до расчёта ranking. Отделить warmup, measurement и drain по client send time. Сохранять successes/errors раздельно и все исходы вместе для violations. Никакого удаления slow outliers, winsorization и смешивания CPU/delay profiles.

Для каждой cell и run вычислить квантили исходных событий; не усреднять оконные p99 и не трактовать pooled запросы всех runs как независимые. Представлять медиану per-run p99 и разброс отдельных точек. Для primary effect использовать paired log-ratio p99 или paired difference violations, как ниже.

## Эффекты и интервалы

Для положительных q99 значения d_b=log(q99_DAE,b/q99_Peak,b). Основная оценка отношения — exp(mean_b d_b). Для долей v: d_b=v_DAE,b−v_Peak,b, оценка — mean_b d_b. Goodput ratio аналогичен p99; error rate difference — абсолютные процентные пункты. Нулевой baseline goodput делает ratio неопределённым; перейти к difference и явно отметить невозможность проверки ratio guardrail.

Bootstrap по **целым paired blocks**, 10000 resamples с фиксированным analysis_seed=91001. В каждом resample переоценить эффект; percentile CI. Основные графики — двусторонние 95% CI; при n=10 подчёркивать ограниченную точность. Для индивидуального условного CI квантиля внутри run допустим moving-block bootstrap временных bins как exploratory, с длиной блока, выбранной по pilot autocorrelation; не использовать iid bootstrap requests для confirmatory inference.

H1/H2/H3 образуют семейство трёх подтверждающих утверждений. Для каждой необходимой границы применять односторонний уровень α=0.05/3, то есть confidence 98.333…%. H1 и H2 — intersection-union: утверждение проходит только при выполнении **всех** своих superiority/non-inferiority и guardrail условий. Дополнительная поправка внутри такого пересечения не нужна; всё семейство защищено Bonferroni. Двусторонние 95% CI для читателя не подменяют эти границы принятия.

H4/H5 и остальные contrasts — exploratory, без заявлений confirmatory significance. Показать эффект, CI, число сравнений и отсутствие поправки; для H5 инженерный порог не превращать в доказанную asymptotic complexity. Если строятся p-values для вторичного анализа, заранее определить отдельное семейство и Holm correction; не смешивать их с основным bootstrap rule.

## Точность часов

Миллисекундное измерение k6 даёт quantization uncertainty примерно ±1 ms для разности двух timestamps при отсутствии clock step. В дополнение к bootstrap для H2 вычислять консервативную верхнюю границу ratio, заменяя каждый q_DAE на q_DAE+1 ms, а q_Peak на max(q_Peak−1 ms, r_min), затем применять тот же block estimator. H2 принимается только если и эта граница <1.05. Иначе точности прибора недостаточно для данного non-inferiority claim; не называть такой исход доказанным ухудшением.

Для H1/H3 сделать worst-case SLO sensitivity: собственные durations в [L−1,L+1] считать нарушениями, comparator durations в этом диапазоне — соблюдением; ошибки остаются нарушениями. Confirmatory superiority требует пройти и этот консервативный вариант, иначе outcome=measurement-limited. Для прочих графиков показать sensitivity L=99/101 ms. Sub-ms routing overhead измеряется Go monotonic spans/microbench, не клиентским Date.now().

## Достаточность повторений

Начальный n=10; pilot-only оценка expected interval width может увеличить план до n=20 до финальных данных. Выбранное n и метод оценки записать в preregistration. Точный power на «ожидаемый выигрыш» сейчас неизвестен; его нельзя выдумать. Недостаточно узкий CI приводит к неопределённому выводу, а не к произвольному добору seeds.

## Переходные процессы

Выравнивать по logged event application interval. Строить per-run линии и pointwise intervals по blocks; pointwise ribbon не является одновременной доверительной полосой. Adaptation — показывать censoring/unstable_reference и долю runs, стабилизировавшихся к заданным horizon 30/60/120 s, где фаза достаточно длинная. Не брать среднее только по успешно адаптировавшимся runs. Для сравнения ограниченного времени можно использовать restricted mean до общего horizon, но определить его до анализа и сохранить censor indicators.

## Итоговая интерпретация

Для каждого вывода указать: population (стенд/профиль), нагрузку, baseline, effect/CI, guardrails, число valid/invalid runs, альтернативное объяснение. Отсутствие значимости не доказывает эквивалентность. Отличие <практического порога может быть статистически заметным, но не полезным. Один удачный сценарий не даёт общего превосходства.
