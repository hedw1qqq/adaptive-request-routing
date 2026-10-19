# T17 — whole supplied-block bootstrap

19.10.2026. analysis.bootstrap по [analysis plan](../architecture/analysis-plan.md) и [statistical-analysis](../experiments/statistical-analysis.md). Pure calculation layer, без raw IO, hypothesis decisions или scientific eligibility. T17 остаётся In Progress.

## Контракт

block_bootstrap(blocks, resamples=10000, seed=91001): ≤64blocks,≤8matching endpoints, каждый block имеет unique positive integer block_id и effects={name:{value:finite number|null,reason:null|string}}. Finite values преобразуются в float. IDs и endpoints канонически сортируются, caller input не меняется. Missing value требует reason и делает весь endpoint unavailable; исходный block не удаляется, другие endpoints используют все nblocks. Empty/all-missing не создаёт фиктивные resamples.

Каждый bootstrap draw — один вектор nиндексов с replacement, общий для всех endpoints. Arithmetic means возвращаются в исходной шкале effects; для log ratios caller ещё должен выполнить exp после averaging/bounds. Resamples не считаются новыми независимыми наблюдениями. Output хранит исходные block effects, counts, seed, requested/actual B, percentile_method, point/95%CI/family bounds или null+reason. scope=calculation_only, pair_identity_verified=false, research_results=false. Реальные pair/cell/config/valid-n/provenance должны проверяться до scientific wrapper.

Percentile convention — empirical inverse CDF, integer ceil(B·p): [1/40,39/40] для центрального95% и отдельные one-sided family bounds по1/60,59/60. Family pair не является обычным95% interval. Finite-sample coverage не доказана одной реализацией percentile bootstrap. B1–10000 допустим для unit/calculation, protocol2 использует10000/seed91001; не выбирать B/seed по желаемому результату.

## Проверка

```powershell
python -m unittest tests.test_analysis_bootstrap
python -m unittest discover -s tests -p 'test_*.py'
```

Tests сначала RED от отсутствующего module, затем GREEN. Ручной enumerable двухблочный fixture охватывает00/01/10/11 и доказывает shared draws для двух endpoints. Отдельный40draw fixture отличает inverse-CDF quantiles от linear interpolation. Constant blocks, seed/input permutation determinism, missing block preservation, empty/all-missing, invalid types/NaN/Inf/duplicate/key/reason/count budgets и большие finite means проверены.

Самопроверка по adversarial-reviewer (не независимый reviewer) выявила численный defect: деление каждого smallest-subnormal effect до суммы теряло ненулевое среднее. Тест наблюдал0 вместо5e-324; RED→GREEN fix суммирует math.fsum до деления, overflow finite convex mean обрабатывает scaling fallback. Это исправление численного API boundary, не новый performance result. New Hire note: probability ranks нужно переносить в итоговый analysis artifact вместе с method/version (CLI этап ещё открыт). Security assumption: block identities/independence — входные утверждения caller, поэтому flags остаются false; cached summaries не становятся trusted proof.

9focused и полный окончательный Python suite216tests прошли после fix (1 Windows symlink privilege skip), tmp/t17-bootstrap-final-python-20261019.log. Standalone artificial3block/2endpoint calculation с10000resamples повторён при reversed input: exact JSON SHA25642139c51b4cc06402e6bbbff8e697cdbee362e3733bba0c658acc27596679be6, tmp/t17-bootstrap-reviewed-calculation-20261019.json. Это arithmetic fixture, не экспериментальные данные или inferential claim;3supplied blocks не заменяют preregistered n10/20. Go production code не менялся; exact hosted CI после push проверяется отдельно.

## Оставшаяся работа

Следующий слой преобразует fresh cohorts в matched H1/H2/H3 contrast vectors, считает nominal/conservative native ratios и guards, затем проверяет decision sensitivity/t0 bounds. Precision evidence, operational stabilization/censoring, source-bound immutable analysis CLI и V01–V12 остаются обязательными для полной T17. Primary comparator/window/units не определяются этой generic numerical function.
