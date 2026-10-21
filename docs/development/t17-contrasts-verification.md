# T17 — paired effects, native precision requirement и численные primary rules

21.10.2026. [Analysis plan](../architecture/analysis-plan.md), [hypotheses](../research/hypotheses.md), [statistics](../experiments/statistical-analysis.md). Новые pure modules analysis.precision и analysis.contrasts. Go policies/public API и protocol2 endpoints не менялись; новые performance measurements отсутствуют.

## Контракты и значение результата

native_precision_requirement(error_bound_ns,pilot_references) проверяет численное условие δ≤min(50000ns,min(q)/200). References — DAE/no_age blocks1001–1003, minimum отдельно по каждой arm. Comparison integer-based; fractional displayed limit не округляется в ложный pass. Missing/nonpositive reference или unknown bound дают criterion_satisfied=null с причиной. Функция не доказывает абсолютную погрешность: precision_evidence_verified/h2_eligible=false даже при numerical true. Peak reference вместо matched no_age rejected.

check_pair_configurations(H1|H2|H3,treatment_config,comparator_config) проверяет schema, роли DAE/default↔DAE/no_age или Peak/default, default policy parameters, delay/N4/scenario labels и exact common fields. H1/H2 различаются только variant/β; H3 разрешает полную разницу policy. Это **configuration agreement**, не воспроизведение canonical job, не проверка регистрации α/fault schedule и не source/run pairing proof. Соответствующие flags false; production Go compiler/fresh batch audit должны отдельно подтвердить полный job/config/seed/phase join.

paired_effects получает разные cohort run IDs с equal window width/SLO и совместимыми sensitivity roles. Проверяются counts, schema/version types, full-call/native interval names/sample sizes/ordered quantiles и отсутствие скрытого native subset. Формирует violation/error differences через integer cross-products, log goodput ratio, nominal/conservative native p99 log ratios. log1p сохраняет near-unit effect; missing/zero q/goodput, unknown δ или denominator≤0 не заменяются epsilon. Возвращает block effects с null+reason и calculation_only.

contrast_summary(H1|H2|H3,pairs) выполняет shared whole-block bootstrap. Primary widths5s/300s/60s фиксированы для S1 E05a/E01/E05a. Different run-local starts допустимы; соответствие actual t0/measurement ещё требует отдельного clock/fault binding. H2 отвергает full-call quantization variant. Nominal и sensitivity variants не смешиваются. Display ratios — exp(log means/bounds); comparisons выполняются в исходной шкале, log thresholds=log1p(.05)/log1p(-.02). Superiority/<1.05 strict, goodput≥.98/error≤.005 inclusive; практический порог improvement>.005 оценивается отдельно.

**numeric_rule_satisfied не является решением о подтверждении H1–H3.** scientific_conclusion=null с причиной, h1/h2/h3_eligible=false, comparison_roles_verified/precision_evidence_verified=false. Nominal H1/H3 calculations ещё не объединены с mandatory ±1ms и left/right applied-time sensitivity. Required native precision numeric condition ещё не связан с independently verified accuracy evidence. Valid n10/20, manifest/source/job pairing и preregistration контролирует следующий artifact driver. Один или три artificial blocks в unit tests не создают независимые scientific observations.

## Проверки

```powershell
python -m unittest tests.test_analysis_contrasts tests.test_analysis_precision
python -m unittest discover -s tests -p 'test_*.py'
go build -o <fresh-experiment> ./cmd/experiment
python -m tests.contrast_config_check --experiment <fresh-experiment> --output <fresh-directory>
```

-18focused tests прошли RED→GREEN, включая default roles/β-only/foreign seed/tau/deadline/scenario, fractional precision limit и matched pilot min, zero/missing values, native δ denominator и near-unit accuracy.
- Проверены numeric H1/H3, exact H2 1.05 rejection, inclusive goodput/error guards, practically-small effect, quantization variant, empty/unavailable, wrong windows/SLO/identity/counts/native subset. Self-review regressions observed RED для bool/foreign version header и full-call interval/sample mismatch, затем GREEN после strict checks. Это не независимое ревью.
- Actual fresh Windows Go1.27.2 resolver выдал5synthetic job resolutions для E01 и E05a; Python подтвердил3configuration comparisons H1/H2/H3, common plan/template/block и обязательные false science flags. Локально tmp/t17-contrast-config-20261021/check; CI повторяет checker в schemas job. Ни HTTP workload, ни pilot не запускались.
- Standalone artificial10blocks/comparison, default10000resamples, H1/H2/H3 numeric summaries повторены с reversed input, exact JSON одинаков. tmp/t17-contrast-known-data-20261021.json SHA256940b983f21863a0587d7824abe3384fbc29c43213ad0f21584f1c96f5564ae36. Файл явно synthetic_test_fixture/research_results=false; заданный в нём δ=0 — арифметический input, не установленная погрешность k6.

Окончательно18focused/237full Python tests OK (1 Windows symlink privilege skip), tmp/t17-contrasts-final-python-20261021.log. Fresh executable buildinfo подтвердил Go1.27.2. Предыдущий7dddd56 [CI39656219311 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39656219311) подтвердил correction functional invalid-quality handling. Новый exact hosted run проверяется после push, local Go build не выдаётся за новый полный Go/race suite.

## Следующий шаг

Связать calculations с fresh raw/job/batch verification, valid paired identity и metadata; объединить nominal/quantization/applied-boundary variants и precision evidence, сохраняя invalid/measurement-limited/inconclusive. H2 artifact должен включать absolute per-run full-call p99/SLO/errors и blocked/connect companions из raw; одних effects из этого module недостаточно. Затем operational stabilization/censoring, analysis CLI/provenance и V01–V12. T17 остаётся In Progress; scientific/main readiness не достигнута.
