# T17 — первый слой аналитики: client cohorts

19.10.2026. [Scoped plan](../architecture/analysis-plan.md), canonical [metrics](../experiments/metrics.md). analysis.cohorts реализует pure bounded nearest_rank и summarize_cohort без IO/новых dependencies. Это часть T17, а не готовый statistical pipeline.

## Контракт и границы

summarize_cohort принимает schema-valid client events, expected_run_id, [start_ns,end_ns), explicit sent_count, optional planned_count и sensitivity_role treatment/comparator. Count supplied by caller не аттестован функцией: результат содержит scope=calculation_only, supplied_send_count_verified=false и research_results=false. C≠A отвергается; отсутствие terminal само по себе нельзя определить без внешнего completeness evidence. Raw namespaces/clock domain не смешиваются.

Send cohort включает drain completions. Completion throughput считает все terminals в окне, включая warmup sends. Goodput/error/SLO считаются по send cohort; late success — success для error fraction и violation для SLO. not_sent outcome не k6 drop. Planned count не восстанавливается из terminal rows; unknown/zero denominators сохраняют null+reason. Empty successes и missing native success timing не превращаются в biased native p99 по оставшимся values. Native interval не end-to-end; H2 precision gate не реализован и не заявляется пройденным.

Quantiles nearest-rank используют integer ceiling, без averaging bins/interpolation. Full-call success и all-terminal durations раздельны. ±1ms SLO sensitivity меняет compliance, но не исходные duration/quantiles/errors. Все rows, включая вне выбранного окна, проходят schema/unit/identity checks. Duplicate request/work_index, foreign run, noninteger ns, alias drift и limits rejected. Default≤200000/max10000000 rows, O(M) memory/O(M log M) sort; в analysis CLI ещё потребуются file/byte bounds и fresh provenance.

## Проверки и повторение

Tests tests.test_analysis_cohorts прошли RED→GREEN от отсутствующего analysis package. Ручной fixture:3measurement sends,2successes,1error,2SLO violations; completions в окне3, success completions2, один поздний success в drain. Проверены nearest-rank n1/n100/empty, all-errors, missing native, ±1ms boundaries, zero/unknown denominators, duplicate/foreign вне окна и count/limit/window/role negatives.

```powershell
python -m unittest tests.test_analysis_cohorts
python -m tests.cohort_check --input <closed-functional-compose-run> --output <fresh-json-outside-raw>
```

Functional checker заново вызывает verify_run и требует integrity/execution/configuration/events/generator PASS и completed receipt, затем рассчитывает описательную measurement cohort. После глобального A=C audit send offsets terminal stream определяют subcohort; это не доказательство независимой точности часов или scientific eligibility. Source inventory повторно проверяется до output, destination fresh/outside raw.

Actual offline integration на сохранённом batch-cli-normal-20261013/runs/br_4651faed27d2b663cbed03b4732eb9d3:90measurement client terminals/successes, checker/verifier cohort counts совпали, original raw не менялся; output tmp/t17-cohort-functional-20261019.json. Это пересчёт functional fixture, не новый workload run, pilot или результат сравнения методов. CI добавляет такой checker к собственным normal/CLI functional outputs.

Окончательно:9focused и полный Python suite207 tests OK (1 Windows symlink skip), tmp/t17-cohorts-final-python-20261019.log. Output-boundary test запрещает calculation output внутри raw ещё до чтения. Go production code не менялся. Предыдущий16d8480 [CI39310573177 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39310573177); dd60856 [CI39308091412 attempt2 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39308091412), исходный runtime collection failure не скрыт и причина не установлена. Exact новый hosted CI проверяется после push.

## Следующая реализация

Paired block identities/contrasts H1/H2/H3, whole-block bootstrap и guards/sensitivities, precision/null/censoring, adaptation, artifact CLI и V01–V12 обязательны для полной T17. На этом слое нет H1–H3 decisions или разрешения main; Issue17 остаётся In Progress.
