# T17: saturation и exploratory ablations — 22.10.2026

[ADR0048](../adr/0048-secondary-analysis-figures.md) добавляет `analysis.secondary`, optional `secondary` в свежий batch calculation и adapters V06/V09. Всего доступны 10 adapters; V01/V08, physical class diagnostics, complete eligibility и clean reproduction остаются обязательными. T17/AC12 не закрыты. Go policies/public API/raw schemas не менялись.

## Проверяемая семантика

V06 сохраняет intended E09 α, всю объявленную сетку, preliminary/registration/source metadata и отдельно actual measurement rps/C_ref. Rate берётся из measurement hold stage resolved config, а не из warmup start rate LoadPlan. Разные α с одинаковым округлённым rps остаются разными cells. Нельзя считать α=1 подтверждённой capacity, выбирать onset из графика или превращать reference metadata в доказательство пилота. Точки — отдельные runs, per-rate block IDs/n доступны в таблице.

V09 включает DAE/no_age, DAE/single, DAE/Peak no_explore и Peak/with_age только в protocol-2 cells/series. Проверяются canonical/raw/config/run/cohort/phase identity, exact seeds/order stratum/plan/template/load и зарегистрированная policy delta. Comparators переиспользуются внутри одного selected observed attempt; смешивание попыток запрещено. Single сохраняет beta/age по [ADR0047](../adr/0047-single-age-diagnostics.md).

Окно V09 — весь measurement соответствующего scenario. Mean paired SLO/error differences и geometric mean full-call-success-p99/goodput ratios — exploratory endpoints, не H1/H2/H3. Nominal IDs2001…n для S1/S4a, первые5 для S4b/c; missing block запрещает subset estimate/CI. Missing endpoint сохраняет block и даёт null этому endpoint. Shared-draw bootstrap рассчитывается в analyzer до publication; renderer читает saved estimates/95%CI. Primary family criteria/scientific decisions не добавлены.

## Проверки

- 8 новых pure tests: все variants, n10/20, ручные effects, all-errors, missing/invalid metadata/seed/load/phase/policy/plan/template/run/cell, whole-attempt selection, первые5matching blocks, registered E09 grid и совпавшие округлённые rates, duplicate/budget/input-order cases.
- 2 новых figure tests: exact table scales/coverage/nulls, старый artifact без secondary, scientific-header rejection, byte-identical повторный SVG/PNG/CSV export с explicit synthetic/exploratory labels.
- Полный Python suite: **329 tests OK, 1 Windows skip, 234.030 s**, `tmp/t17-secondary-python-full-20261022.log`, до добавления permutation test/final ordering/layout. Затем **24 focused tests OK, 47.768 s**, `tmp/t17-secondary-final-focused-20261022.log`, включая новый regression. Финальный набор содержит330tests; полный локальный запуск не приписывается финальной ревизии. Exact checkout проверяет новый CI.
- Native Go1.27.2 resolver →24canonical jobs→24closed synthetic raw runs→9saturation points/9matched paired blocks. Реальных workload runs —0. При artificial C_ref=2 три α=.8/1/1.2 дают одинаковые2rps, а warmup start rate1rps; intended grid не потеряна. Все nominal samples неполны и остаются без aggregate inference. Этот контролируемый join проверяет Go DTO/raw/calculator agreement, **не заменяет verify_batch/source attestation или исполненный batch**.
- Отдельный fresh production CLI на3сохранённых synthetic batches:11audited raw runs,9run calculations. V09 получил3paired observations в E01/E05a, nominal1/10 → summary=null. Все attempts/invalid/aborted slots сохранены existing batch audit. V06 без E09 data остаётся unavailable.

Первоначальный render test корректно отверг смешение registered и preliminary планов; исправлен fixture, guard сохранён. Дополнительный permutation test воспроизвёл зависимость порядка saturation rows от порядка batches (RED); добавлена canonical сортировка, regression GREEN. Cross-cell negative проверяет одновременно допустимые series и несовпадающую cell, чтобы не проходить из-за постороннего rejection. PNG V06/V09 просмотрены; повторяющиеся y labels убраны с внутренних panels, данные не обрезаны.

## Сохранённые artifacts

| Artifact | SHA256 | Назначение |
|---|---|---|
| `tmp/t17-secondary-canonical-20261022/analysis.json` | `90ad0cf7ed46b3f99947fdf3e41cff92905874ebe562a40f0841a547a4098df6` | Fresh whole-batch CLI;3secondary pairs, summaries unavailable |
| `tmp/t17-secondary-canonical-final-figures-20261022/figures.json` | `a799ebf392acd55f4d0783cd4004546167779f03736faa66b84f4fea77f26157` | V09 на freshly audited synthetic batches; storage-only verify,10 459 902bytes |
| `tmp/t17-secondary-go-final-20261022/summary.json` | `73b90ccb9aeda4ab8f12b420d1c748b377d58b5a1eda17fd6e387d9a3e989ad5` |24actual Go resolutions/closed synthetic raw;9saturation/9pair blocks, no execution/source claim |
| `tmp/t17-secondary-go-final-20261022/analysis/analysis.json` | `144cbf2b20715c8ee8504b9bd69fd79212a388ed6b58c98affa255871ae79560` | Контролируемый Go/raw join DTO, явно not_executed_batch |
| `tmp/t17-secondary-go-final-figures-20261022/figures.json` | `590a4f4f82461a43db1275a0ce0e6ac6853b77af9c9d99ad4d6f91bafa757ef9` | Labeled SYNTHETIC TEST DATA, V06/V09 и temporal plots,24 263 198bytes |
| `tmp/t17-secondary-known-final-figures-20261022/figures.json` | `48843b39e5c436e3b2b570e846ad770ebb91411f6c8584281e9874cc15287de3` | Pure known DTO, single5/5: effect−.1, full-call p99 ratio1/11; это тестовые числа, не исследовательский результат |

Known DTO source analysis SHA: `4d22348babb179b3ef6bf60fc10402ff664cdb66479552139b67fe581f1eed96`. Указанные outputs неизменяемы; предыдущие trial exports сохранены отдельно. Final figures созданы после canonical ordering/layout correction; parent calculations и Go chain — перед этой последней correction, затронувшей только ordering/display. Это observed source/input fingerprints, не loaded-code/source proof. Render/storage PASS не доказывает measurement accuracy, pilot/freeze validity или научное преимущество. Новых нагрузочных экспериментов не выполнялось.

## Повторение из checkout

С exact `requirements/analysis.lock`:

```powershell
.venv/Scripts/python.exe -m unittest tests.test_analysis_secondary tests.test_analysis_secondary_figures tests.test_analysis_batches tests.test_analysis_figures
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_*.py'
go build -o tmp/experiment-secondary.exe ./cmd/experiment
.venv/Scripts/python.exe -m tests.secondary_config_check --experiment tmp/experiment-secondary.exe --output tmp/secondary-check-new
.venv/Scripts/python.exe -m analysis figures --input tmp/secondary-check-new/analysis --output tmp/secondary-figures-new --data-label "SYNTHETIC TEST DATA"
```

Output directories должны отсутствовать. CI schemas job выполняет тот же24-job Go check после build resolver. Production analysis по-прежнему принимает fresh raw descriptors, а не этот cached fixture artifact. Полные командные контракты — [interfaces](../architecture/interfaces.md), [ADR0043](../adr/0043-immutable-analysis-cli.md).

Локальные tmp archives не входят в checkout; unit/checker создают собственные synthetic inputs. Внешнее приватное backup storage не выбрано. Scientific prerequisites, physical E11/E11b queue/service-time semantics и clean independent reproduction требуют дальнейшей работы; main серия не запускалась.
