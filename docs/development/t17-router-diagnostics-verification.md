# T17 — age/health diagnostics: проверка22.10.2026

## Коррекция single после проверки вариантов

[ADR0047](../adr/0047-single-age-diagnostics.md) исправляет admission аналитики: `variant=single` сохраняет age term и same-pair counters, меняется только τ_s=τ_f. Исходный негативный Python-тест ошибочно принимал это имя варианта за случай одной healthy replica (m=1). Go ConfigFor/selectLatencyLocked и algorithms.md однозначно различают эти случаи; формулы и Go production code не изменялись.

Новый Python positive test воспроизвёл `age flag outside DAE pair policy` до исправления (RED), после удаления трёх variant exclusions проходит (GREEN). `single` с age change получает observed first event; без recorded change — right_censored вместо not_applicable. Fresh synthetic raw с корректными single parameters проходит analyze_run/event_series, сохраняя scientific flags false. Go fake-clock test расширен Single; отдельный тест подтверждает отсутствие pair flags при m=1. Linux Go1.27.2 focused `-race` PASS, Windows focused Go PASS, gofmt clean. Python **33 focused tests OK, 42.379 s** (`tmp/t17-single-diagnostics-python-20261022.log`); после уточнения exact negative rejection reasons отдельно повторён соответствующий test — OK. Полный suite финальной коррекции проверяет CI; локальные 317 tests из event-figure milestone не приписываются этой ревизии.

Исходные raw и старые analysis artifacts не изменялись. Новых нагрузочных/научных runs нет. Следующий функциональный шаг остаётся V06/V09; этот bugfix не закрывает T17/AC12, accuracy или freeze gates. Ниже сохранены свидетельства первоначального diagnostics milestone.

[ADR0044](../adr/0044-router-clock-diagnostics.md): `analysis.router_diagnostics` и `run_inputs` integration. All-receipt age counts/first event, sampled trace validation, conditional clock translation, health epoch chains/downtime и event-boundary/UP→stabilization intervals. Public Go/raw contracts и политики не меняются. Result/source/scientific flags не повышаются.

## Проверки и границы

10new tests; **300full Python tests OK,1Windows skip**,169.074s; `tmp/t17-router-diagnostics-python-20261022.log`. После добавления explicit reasons nullable point-delay/absolute accuracy повторены23focused router-diagnostic/run-input tests — OK. Покрытие: successful bracket intersection/±1ms assumption, missing/inconsistent clocks, NoAge/zero first, no sampled-first inference, exact/ambiguous/censored boundaries, shared health origin/epoch/order, trace projections, duplicate/foreign/units/aggregate budget, missing binding и semantic-invalid diagnostics. IO/hash/budget failures propagate; invalid semantic diagnostics сохраняются отдельно от available measurement cohort.

Health first_recorded transition не доказывает completeness health log; absence not_observed. Age right_censor условна на полные router receipts; original run adapter допускает calculations только после fresh CORE closure audit. Quantization Q=1ms не absolute clock accuracy: wall steps/drift неизвестны, даже при nonempty interval. Нельзя переносить этот diagnostic envelope на H1 precision gate.

## Go Recorder DTO cross-check

Новый test `TestRouterDiagnosticFixtureExport` передаёт production Recorder заранее заданные immutable Decision/Completion/Health DTOs на fixed synthetic times. Он **не запускает policy workload, HTTP или реальные clock measurements**. Linux Go1.27.2 focused `-race` PASS. `tests.router_diagnostic_check` добавляет явно synthetic client wrappers и проверяет serialization/projection:

- 3router receipts/3traces/2health events; age_active2/age_changes2.
- First recorder decision offset1.020s; conditional relative interval[.999,1.011]s, не точечная measured latency.
- Same-recorder DOWN→UP2s; source raw не изменён, research_results=false. Обе replicas остаются UP во время всех pair decisions; DOWN2.1s/UP4.1s происходят после них.

`tmp/t17-router-diagnostics-go-coherent-check-20261022/summary.json`, SHA256 `603621bdfe6b375241d82b2d44c339c098c7d54d5a58991f189f4b9056856a0e`. Source file hashes внутри summary. Generic retention inventory требует execution receipt и к этому DTO fixture неприменим: checker проверяет bounded regular files/bytes без фиктивного receipt. CI дополнен real Go→Python step.

Повторение с новыми directories:

```powershell
wsl.exe -d Ubuntu-22.04 --cd /mnt/c/Users/ivglu/Desktop/диплом --exec env ARR_ROUTER_DIAGNOSTIC_FIXTURE_DIR=/mnt/c/Users/ivglu/Desktop/диплом/tmp/router-diag-new /home/igor/.local/share/arr-toolchain/go/bin/go test -race ./internal/observability -run '^TestRouterDiagnosticFixtureExport$' -count=1
.venv/Scripts/python.exe -m tests.router_diagnostic_check --input tmp/router-diag-new --output tmp/router-diag-check-new
.venv/Scripts/python.exe -m unittest tests.test_analysis_router_diagnostics tests.test_analysis_run_inputs
```

WSL/toolchain paths выше относятся к текущему host; на Linux CI используется pinned Go в PATH и fresh RUNNER_TEMP, не эти локальные paths.

## Raw adapters / immutable CLI

Existing Go1.27.2 resolver `tmp/t17-periodic-20261022/experiment.exe`: Go production code не менялся;8canonical scenario configurations→synthetic raw diagnostic joins прошли. Не source proof текущего dirty tree. Summary `tmp/t17-router-diagnostics-config-20261022/summary.json`, SHA256 `ce68d06df65b8eea6fc2bf742bdf98a3b876e5075c36dec91c49ea391843b56f`. Zero-age inputs остались right_censored; empty health logs не создали DOWN/UP.

Actual retained E01 `br_4651faed27d2b663cbed03b4732eb9d3`:90measurement clients, zero recorded age flags,390successful brackets включая warmup. Conditional translation width11,644,612ns; absolute error unknown. Report `tmp/t17-router-diagnostics-retained-final-20261022.json`, SHA256 `daa6daf53234939570ee585324e65c9ef97b355cf5e6361ef24dbe75c70ff6b4`; raw inventory unchanged. Это повторный offline анализ старого functional run, не новое измерение.

Actual immutable CLI на3synthetic batches/11runs: `tmp/t17-router-diagnostics-canonical-final-20261022`; analysis.json SHA256 `8035d8c91b298db668a013b43e438126701b25966d9bf1d052aa29e4325d0a46`. Primary coverage1/10, summaries unavailable, all attempts retained; verify storage-only. Functional batch CLI также сохранил2runs/2attempts без canonical inference; per-run diagnostics для noncanonical batch не придумываются.

72013b4 [CI39779790858 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39779790858). Новый CI после push. Scientific precision/sample/freeze/exclusion eligibility и V01–V12/clean reproduction остаются открыты; T17/AC12 не закрыты, main не запускалась.
