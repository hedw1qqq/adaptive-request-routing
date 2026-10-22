# T17 — temporal diagnostics: проверка22.10.2026

Реализованы [ADR0042](../adr/0042-temporal-diagnostics.md) и соответствующий раздел [analysis plan](../architecture/analysis-plan.md). `analysis.periodic` рассчитывает exact-moment lag, exact-fraction oscillation и peak-minus-pooled-tail для E08; `periodic_inputs` присоединяет проверенный config/raw через existing reader. `transitions` дополнен full5s post-event overshoot. `run_inputs` сохраняет оба diagnostics внутри существующих quality/source/late inventory guards; batch integration наследует их в run_calculations. Публичный Go API/protocol2/primary contrasts не меняются.

Все числа ниже — проверки известных искусственных данных или сохранённого functional run. Научная серия и новые workload runs не выполнялись. Source/pair/precision/freeze/absolute clock error не выводятся из этих calculations.

## Проверки

Полный Python suite: **281tests OK,1Windows skip**,104.076s; `tmp/t17-periodic-python-20261022.log`. После усиления двух known-signal assertions отдельно повторены оба соответствующих tests — OK. Новые9tests охватывают направление и known10s lag, large baseline, exact ties/negative correlations, missing/constant inputs, exact reservation fractions/empty bins, pooled-tail ranks, sparse samples, unaligned final window, config adapter/IO errors и late raw mutation. Existing stabilization/run tests дополнены overshoot/quality assertions.

Go production не менялся. Для config checker freshly built resolver Go1.27.2 windows/amd64: `tmp/t17-periodic-20261022/experiment.exe`. Это local dirty-tree functional binary, не committed source proof. `tests.transition_config_check`:8scenarios E03/E05a/E05b/E06b/E07/E08/E11/E11b,12transitions; E08 measurement720sends,96bins/16plateaus/8cycles при synthetic C_ref2. Sparse samples оставляют lag/overshoot/adaptation unavailable. Checker не запускает services, Docker или fault injection.

Existing whole-batch checker также прошёл: `tmp/t17-periodic-batch-20261022`,3batches/11retained runs/13paired variants. При nominal n10/available1 inference остаётся unavailable; prior invalid attempt/nonprimary defect/global duplicates/late mutation не скрыты. Новые diagnostics не изменили primary selection/guard semantics.

Повторение, каждый output directory новый:

```powershell
go build -o tmp/temporal-check/experiment.exe ./cmd/experiment
.venv/Scripts/python.exe -m tests.transition_config_check --experiment tmp/temporal-check/experiment.exe --output tmp/temporal-check/scenarios
.venv/Scripts/python.exe -m unittest tests.test_analysis_periodic tests.test_analysis_transitions tests.test_analysis_run_inputs
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_*.py'
```

## Artifacts и известные значения

| Локальный artifact | SHA256 | Проверяемый факт |
|---|---|---|
| `tmp/t17-periodic-config-20261022/summary.json` | `ce68d06df65b8eea6fc2bf742bdf98a3b876e5075c36dec91c49ea391843b56f` |8Go configurations→synthetic raw diagnostics |
| `tmp/t17-periodic-known-20261022.json` | `e546735ac233fd53ee5945ccc732ebdbbea819e7e258f50f848109a10b88c71a` |120s/20rps artificial delayed response: lag10s,24bins; plateau overshoots0/0/20ms/0 |
| `tmp/t17-periodic-functional-20261022.json` | `00d3292176433fb52f067cce9848184e2f61ca59459c27ea6ee0e1eee16a57c4` |Actual retained E01:90measurement clients, periodic not_applicable; input inventory unchanged |

Known raw signal воспроизводится в `test_known_lag_direction_and_large_baseline`: target low/high30s, response переключается10s позже. Tail quantile tests отдельно различают10/200 и11/200slow successes: pooled nearest-rank p95 меняется с10ms на100ms; mean двух window p95=55ms не используется. Transition tail test сохраняет последние5s до end120s при t0=2ms; final spike не исчезает из peak. Signed negative peak-minus-reference не clamp.

## Ограничения

Lag grid5s и диапазон30s задают resolution/search limitation; curve/n_pairs показываются целиком. Correlation с target offered rate не доказывает physical causal delay или фактическую частоту отправок. Tail последних10s E08 не аттестован equilibrium. Cycles одного run не independent blocks.100success threshold — preregistered convention, не гарантия точности p95; accuracy остаётся отдельным gate.

T17/AC12 открыты: measurement/precision/sample/freeze/exclusion eligibility, age/health-clock diagnostics, immutable CLI с повторными external/raw guards после staging/fsync, V01–V12 и clean reproduction. Multiday main требует отдельного бюджета.
