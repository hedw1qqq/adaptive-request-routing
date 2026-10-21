# T17 — operational stabilization/censoring,22.10.2026

Реализованы analysis.transitions и raw adapter analysis.transition_inputs по [ADR0041](../adr/0041-operational-stabilization.md), подключены к analyze_run/whole-batch outputs. Это retrospective diagnostics, не H1/H2/H3 result или доказательство точности времени. Source/measurement/freeze prerequisites не повышены.

## Контракт и уточнения

Client/router records валидируются один раз, включая IDs/units/tokens/join и rows вне окон; aggregate budget и≤64bins ограничивают обработку. Окна — client send cohorts с drain terminals. Reservations присоединяются по request_id, router clock offsets не вычитаются из client time. Reference p95/errors pooled, reference shares — mean10s-bin vectors. Comparisons exact: latency10%/floor1ms, errors .01, L1 shares .1;≥100successes на bin.

Observed adaptation0, right-censored horizon и unavailable остаются разными исходами. Missing samples дают reference.stable=null с причиной; unknown earlier triple запрещает объявлять поздний verified triple самым ранним временем. Horizon — последний проверяемый grid start. Earliest reporting offset=t_start+30s — только confirmation lower bound; output.minimum_data_offset_ns учитывает future reference/поздние terminals. Быстрая стабилизация к плохому plateau не скрывает его SLO/errors/goodput.

Raw adapter охватывает E03/E05a/E05b/E06b/E07/E11/E11b. E03 — только scheduled restoration90s в client clock; fault events — actual target send/ACK envelopes + conditional binding, nominal/left/right отдельно. Fixed reference вне projected phase unavailable, без clamp/stretch. Absolute clock error=null. Primary5s/60s contrasts не изменены; source/quality/late raw guards сохранены.

## Проверки

9новых known-data unit tests: zero adaptation/offline reporting, inclusive latency/floor/error/share thresholds, mean-vs-pooled shares при разных denominators, sparse/empty/all-error/unstable reference, earlier unknown/known failure, genuine shifted-grid right censoring, drain/bad equilibrium, short/invalid phases и identity/record/replica budgets. Existing12run-input tests дополнены actual ACK/conditional reference/missing/foreign binding assertions.

Полный Python suite: **272tests OK,1Windows skip**,90.658s; лог `tmp/t17-transitions-python-20261022.log`. Новых Go production изменений нет; broad Go checks локально повторно не заявляются. [0c92874/CI39675109974 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39675109974). Новый CI после push включает scenario/raw checker с freshly built resolver.

## Known artificial outcomes

`tmp/t17-transitions-known-data-20261022.json`, SHA256 `2e4e7bb2e49156143c2cd24699ccc0f637b3813b203c84cb19aba9f83e4fc22f`, помечен synthetic_test_fixture/research_results=false:

- Stable120s case: adaptation0, confirmation30s, minimum_data120s.
- Bad equilibrium: adaptation0 при1200reference SLO violations; скорость стабилизации не выдана за пользу.
- Sparse case: adaptation=null, reference.stable=null/insufficient_reference_observations.
- Shifted-grid case: reference stable, все testable triples failed, right_censored=true/horizon90s, adaptation=null. Reference bins60–120s стабильны, candidate grid начинается5s: это согласованный raw пример, не независимо придуманные несовместимые summaries.

Ни один из этих численных примеров не является наблюдением алгоритма на реальной нагрузке.

## Go resolver → synthetic raw

Existing Go1.27.2 resolver binary `tmp/t17-run-inputs-20261021/experiment.exe` использован для7schema-valid configurations; Go production code с его сборки не менялся. `tests.transition_config_check` создал новые synthetic raw с hold/spike rates, correct workload-class identities и state/stop/start timeline DTOs. **Никакого реального stop/start, сервиса или HTTP load этот checker не выполняет.**

Все7scenarios/12phase transitions прошли fresh audit/adapter: E03330measurement sends, E07360, остальные300; conditional variants сохранены. Низкая synthetic C_ref2 не measurement calibration; все adaptations остались unavailable из-за sample/phase boundaries. Output `tmp/t17-transition-go-final-20261022/summary.json`, SHA256 `cf4955852f6af4d0218bffcdab57e160455e173367dbbf1d2205d97cd55a339c`.

Повторение с новым output directory:

```powershell
go build -o tmp/transition-check/experiment.exe ./cmd/experiment
.venv/Scripts/python.exe -m tests.transition_config_check --experiment tmp/transition-check/experiment.exe --output tmp/transition-check/scenarios
.venv/Scripts/python.exe -m unittest tests.test_analysis_transitions tests.test_analysis_run_inputs
```

Whole-batch checker на новых copies metadata/raw также прошёл:3batches/11runs/13primary paired variants, nominal10/available1 без subset inference; `tmp/t17-transition-batch-check-20261022`. Все прежние invalid/prior-attempt/zero-dispatch/late mutation assertions сохранены.

## Сохранённый functional run

Actual retained CLI run `br_4651faed27d2b663cbed03b4732eb9d3` заново дал90measurement sends и transitions=not_applicable для E01; inventory не изменён. Report `tmp/t17-transitions-functional-20261022.json`, SHA256 `2b545a05be63b1bb97ff88ad1dcfb0f997b6f77250431e3fd906f5bce2d690b4`. Отсутствующий canonical transition не выдуман; новых нагрузочных/пилотных/confirmatory runs нет.

## Остаток T17

Scientific precision/sample/freeze/exclusion eligibility; E08 lag/oscillation/overshoot и age/health-clock diagnostics; immutable analysis CLI с late guards после staging/fsync, V01–V12 figures и clean reproduction. Right censoring не разрешает усреднять только observed adaptations или подставлять horizon вместо значения. T17/AC12 открыты; multiday main требует отдельного бюджета.
