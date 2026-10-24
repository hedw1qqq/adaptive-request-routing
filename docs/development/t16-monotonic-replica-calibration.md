# T16 — три повтора direct monotonic probe replica-1

24.10.2026. Выполнен ограниченный direct k6→replica-1 probe существующим `scripts.calibration_direct`; router в пути отсутствует. Это следующий измерительный шаг после [SDK batch integration](t16-sdk-batch-verification.md), не matched DAE/no_age pilot и не confirmatory series.

## Сохранённые условия

До запуска записаны шесть jobs: seed1001→365,375; seed1002→375,365; seed1003→365,375rps. Во всех jobs warmup10s, measurement20s, deterministic delay10ms/c4/Q64/256bytes,512VUs (preallocated=max), replica CPU0/quota1/GOMAXPROCS1/512MiB, generator CPUs8–11/quota4/2GiB. Supplementary Docker stats включён. Последовательное выполнение; offline audit завершался до следующего load run. Адекватность прогрева и final VU/headroom ещё не квалифицированы.

Использованы app image `sha256:4551f3a71a4b86c4d3d359fc9f2be609ec8b7dd8ec748c077dbe5b201847d441` из committed450165b и shared SDK SHA `aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14`. Plan/source snapshots сохранены в `experiment-data/calibration/monotonic-replica1-repeat-plan-20261024`. Existing helper использует local fixture image tag; controller сохранил его original ID, временно связал tag с указанным image и после серии восстановил original. Свежий independent daemon readback подтвердил восстановление и отсутствие owned containers/networks всех шести runs.

## Наблюдения

Суффиксы в последней колонке однозначно задают `experiment-data/calibration/calibration_direct_<suffix>`. Measurement cohort определяется по actual send offsets [10s,30s), включает terminal completion после окна. Nearest-rank quantiles успешных full-call intervals; в таблице ms округлены до3знаков, raw ns и CSV сохранены без такого округления.

| rps | Seed | Sent / success / error | p50 ms | p95 ms | p99 ms | SLO violations | Suffix |
|---|---|---|---|---|---|---|---|
| 365 | 1001 | 7301 / 7301 / 0 | 10.924 | 11.595 | 15.758 | 0 | 89b401362c59 |
| 375 | 1001 | 7500 / 7487 / 13 | 156.783 | 180.507 | 182.704 | 7500 | b5d4fe8a3ba4 |
| 375 | 1002 | 7500 / 7500 / 0 | 112.258 | 133.831 | 136.498 | 5714 | cb47f26b2e79 |
| 365 | 1002 | 7300 / 7300 / 0 | 11.017 | 12.535 | 19.064 | 0 | c4e6a9db79de |
| 365 | 1003 | 7300 / 7300 / 0 | 11.013 | 13.761 | 21.008 | 0 | c18b49032578 |
| 375 | 1003 | 7500 / 7500 / 0 | 158.332 | 170.572 | 173.736 | 7500 | 3edff961652e |

Global P=A=C=66 600, generator drops0. Measurement sent44 401, success44 388, errors13. Extra send на границе первого окна сохранён: nominal365rps не принудительно превращает7301actual sends в7300. Raw/client/physical IDs/classes/outcomes, counters, source/summary equality, nearest-rank calculations, file hashes и cleanup независимо проверены для всех6runs; quality_verified=true означает именно эту согласованность.

При этом коротком профиле365rps прошёл goodput/offered≥.99,error≤.01,p99≤100ms во всех3runs.375rps не прошёл latency-критерий во всех3; две нулевые error rates не означают соблюдения latency SLO. Диапазоны отдельных p99:15.758346–21.008466ms и136.497794–182.704081ms. Наблюдаемый pass/fail rate gap=(375−365)/365≈2.74%. Это descriptive repeat range, не confidence interval; p99 разных runs не усреднялись.

**Final C_ref=null.** Требуются остальные replica IDs, одновременные четыре равных потока, соответствие final resource profile, generator≥1.5λ_max/headroom и warmup qualification. Direct report source_verified/precision_verified остаются false, native H2 error bound=null; full-call source — Go monotonic ns. Эти данные не объединяются со старой wall-clock/128VU grid как однородная серия. Host isolation не аттестована, scientific H1/H2/H3 conclusions отсутствуют.

## Воспроизводимость и артефакты

Raw/input/settings/runtime/console/replica logs, report, manifest и SHA256SUMS каждого run сохранены локально. `monotonic-replica1-repeat-control-20261024` содержит exact driver, order, per-run audit stdout/stderr и независимый cleanup/tag readback; controller остановился бы при первом execution/accounting failure без автоматического повторения. Все6runs прошли, ordinary overload outcomes сохранены.

`experiment-data/analysis/direct-replica1-monotonic-repeats-v2-20261024`: analysis.json, data.csv, curve.png, curve.svg, recipe.py, SHA256SUMS. Export повторно вычислил все6calculations из raw, сверил reports и late hashes; PNG просмотрен. Graph показывает per-run p99, errors/SLO и goodput без усреднения квантилей. Initial multiprocessing export не имел repository в worker sys.path; failed recipe/log сохранены в original output, исправленный v2 использует новый directory. Эксперименты из-за export error не повторялись.

Analysis SHA `de03f84651e33df2101f3baf576643006000a05e02855f6ecac51a3c6c25c351`. Каталог `experiment-data/manifests/t16-monotonic-replica1-repeats-20261024.json`:213files/110 418 052bytes, SHA `47bf8ff7a3320ae15e5d08ae74c349ebe6e487d34499375f3934ea5b0f6b59ee`; обе linked source catalogs и все entries перепроверены. Всё local-only/ignored Git; independent backup=false по решению автора. T15/T16/T17 остаются открыты.

Read-only повторная проверка на выбранном ПК: `python -m tests.monotonic_direct_check --input <retained-run>` в documented WSL Python3.12.1 с доступной shared SDK dependency. Повторный export запускается из repo root: `python <saved-recipe.py> <fresh-output>`, с pinned analysis dependencies; существующий output не перезаписывается. Новая load series требует fresh plan/control IDs и того же bounded ownership/cleanup процесса.

Следующая измерительная задача — тот же direct profile для replica-2–4, затем согласованный concurrent aggregate profile. До aggregate qualification не суммировать365×4 как измеренную C_ref и не запускать main series.
