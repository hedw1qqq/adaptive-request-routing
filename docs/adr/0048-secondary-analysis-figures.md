# ADR0048 — saturation и matched exploratory ablations

Принято 22.10.2026. Scoped senior-architect plan T17. Расширяется внутренний analysis artifact; public Go/raw schemas, policies, protocol 2 и H1–H3 не меняются.

## Решение и контракты

Новый `analysis.secondary` вызывается из `analyze_batches` после fresh audits/whole-attempt selection и provenance consistency, до final external/raw guards. Он сохраняет calculations в `secondary`; renderer читает эти значения, не рассчитывает новый bootstrap из cached raw paths. Старый artifact без secondary имеет unavailable V06/V09.

V06 получает E09 `e09_alpha`, все три `plan.e09_rates`, preliminary/registration/source reference из проверенного canonical job. Дополнительно сохраняется measurement rate из единственной hold stage resolved config и её отношение к положительной C_ref. Warmup start rate не выдаётся за measurement rate; одинаковые округлённые rps у разных α не объединяются. Все run points сохраняются, drawn только whole selected attempt. График не объявляет α=1 физической capacity и не подбирает onset или новую сетку по результатам. Reference metadata не становится подтверждением pilot selection/precision/freeze. Неподходящая identity/configuration даёт unavailable+reason.

V09: DAE/no_age в S1; Peak/with_age против Peak/default в E05a/E07/E11; DAE/single против default в E07/E08; DAE/Peak no_explore против соответствующего default в E07. Primary defaults переиспользуются из того же cell/block/observed attempt, не создаются новые runs. Nominal IDs2001…n для S1/S4a, первые5 для S4b/c. Canonical config/load/phase/job/template/plan/seeds/order stratum проверяются; common config полностью совпадает, разрешено только зарегистрированное изменение policy и variant. Single сохраняет beta/age по ADR0047.

Exploratory endpoint window — весь measurement соответствующего сценария. Effects: full-call success p99 ratio, cohort goodput ratio, SLO/error fraction differences. Native precision не используется для full-call effect и не объявляется подтверждённой. Все counts/run IDs/window/параметры сохраняются. Paired bootstrap использует существующий shared-draw engine, seed/resamples analysis options; только complete nominal sample получает estimates/95% CI. Missing endpoint не исключает block, missing nominal block запрещает subset summary. Family decision bounds/primary criteria не публикуются как вторичные hypothesis decisions; scientific flags остаются false.

## Риски и проверка

Главные риски: warmup rate вместо offered measurement rate; потеря registered E09 grid; pairing across attempts; mixed templates/seeds/plans; допуск лишнего policy изменения; false independent samples/reused comparators; усреднение window p99; missing coverage с subset CI. Limits наследуют до128batches/4096runs; secondary groups/points имеют дополнительные caps. Invalid/unknown rows сохраняются, нет synthetic eligibility.

Порядок: pure metadata/effect calculation + known-data tests → batches integration → V06/V09 tables/render → fresh Go resolve-job→synthetic raw integration и labelled export → focused/full tests/PNG review → docs/status/Issue17. Нужны negatives всех перечисленных рисков, zero/all-errors, partial coverage, deterministic export. Остаток V01/V08/physical class/eligibility/reproduction не снимается. Изменения science semantics требуют отдельного ADR, не импровизации в renderer.
