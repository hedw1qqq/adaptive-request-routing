# T17 — scoped план проверяемой аналитики

19.10.2026. Senior-architect scope по metrics/statistical-analysis/hypotheses protocol2. Go public API, runner, raw schemas, формулы policies и научные endpoints не меняются. T15 artifact/read/retention contracts доступны; выбор внешнего backup storage и неизвестные scientific gates не мешают разработке на synthetic data и не считаются выполненными.

## Модули и порядок

1. analysis/cohorts.py: pure bounded calculation по schema-valid client terminals; tests/test_analysis_cohorts.py с ручными расчётами. Window=[start_ns,end_ns) в client scenario clock domain. Inputs: iterable events, expected_run_id, start/end, explicit sent_count, optional planned_count, SLO100ms, optional quantization sensitivity role. Counts/квантили/throughputs возвращаются без IO и scientific eligibility. Ни одного запроса или эксперимента этот модуль не выполняет.
2. analysis/contrasts.py + bootstrap.py: H1/H3 differences/guards, H2 native nominal/conservative log ratios, whole paired-block resampling10000/seed91001 и sensitivity; никакого request-level bootstrap вместо blocks. Контракт paired identities и precision evidence фиксировать до CLI. Нет замены null/zero denominator epsilon.
3. Stabilization/censoring/phase lag и diagnostic pair traces: привязка разных clocks только через проверенное evidence; uncertain reference/time boundary сохранять. Правила reference и minimum100successes/10s по metrics. First age-induced decision не full counterfactual trajectory.
4. Immutable raw→fresh audit→analysis CLI, provenance/hash output contract и V01–V12. Descriptive functional mode отделён от confirmatory prerequisites; cached index не scientific proof. Publication uses fresh output/no overwrite, bounded input, dependency hashes и deterministic seeds. Pinned plotting dependencies выбирать на этом этапе с проверкой актуальных источников.

## Первый contract

summarize_cohort(events, *, expected_run_id, start_ns, end_ns, sent_count, planned_count=None, slo_ns=100000000, sensitivity_role=None, max_events=200000) проверяет все rows/identities, затем выбирает cohort по send time, включая drain completions. sent_count — **явный вход**, не утверждение C=A по наличию terminal stream: несовпадение sent_count и cohort terminal count отвергается. Будущий CLI получает counts только после fresh completeness audit; сама pure function не подтверждает происхождение count. not_sent outcome — всё ещё совершённый client HTTP call, а не k6 dropped iteration.

Completion throughput считается по terminal time всех предоставленных rows в том же окне, включая warmup arrivals, завершившиеся в measurement. Cohort goodput — successes по send cohort/T. p50/95/99 nearest-rank integer arithmetic, successes отдельно от всех terminal durations; native success quantiles не рассчитывать по неполному subset при missing native success timing. Empty/all-errors остаются null+reason. planned_count неизвестен → drops/planned-demand fraction null, отрицательные drops отвергаются как противоречие входа. planned_count для короткого subwindow не восстанавливать из full-run summary или произвольного округления.

sensitivity_role treatment/comparator применяет ±1ms worst-case к success в |full_call−SLO|≤1ms: treatment violation, comparator compliance. Errors всегда violations. Nominal durations/quantiles не переписываются. Это sensitivity calculation, не доказательство absolute clock accuracy. Response содержит window/interval names/counts/unknown reasons и research_results=false; результата H1/H2/H3 на этом этапе нет.

## Риски и проверки

Риски: C=A без независимого completeness proof; send/completion cohort смешаны; успехи после drain потеряны; p99 усреднён по bins; missing native timings скрыты; bool/float Ns/NaN/foreign/duplicate ID приняты; planned count восстановлен без valid source; boundary sensitivity превращена в изменение raw. Проверки: ручные arrays, n1/100 и empty, send/terminal boundary, warmup→measurement и measurement→drain, late success/timeout/not_sent, missing native, all-errors, duplicate/foreign вне cohort, limits и iterator single-pass. Whole-block inference и figures остаются отдельными обязательными шагами T17.

Implementation checklist первого шага: tests RED → pure module → focused/full Python → docs/status/Issue17 In Progress → commit/CI. Не закрывать T17 по одному cohort calculator.
