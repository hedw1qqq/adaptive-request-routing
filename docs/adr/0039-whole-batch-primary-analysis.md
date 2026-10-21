# ADR0039 — whole-attempt primary analysis

Принято21.10.2026; продолжение ADR0038 и analysis-plan. Protocol2/API1, научные endpoints, формулы policies и raw schemas не меняются.

Дополнение [ADR0040](0040-analysis-external-provenance.md): descriptors расширены optional evidence paths; successful source/pair provenance может подтверждаться fresh verifiers/late guards. Ниже описан базовый режим без этих proofs; precision/scientific flags не повышаются.

`analysis.batches.analyze_batches` принимает1–128описателей `{root, recorded_root?}`. Перед аналитикой заново проверяются inventories, batch audit и captured full plan/template bindings. После всех расчётов повторно проверяются inventories всех roots. Cached report и external proof verdict не входные параметры. IO/mutation/budget error запрещает возвращение готового результата. Output только в памяти; immutable CLI publication — следующий слой.

Принимается единственная полная observed attempt. Все методы этой attempt проверяются, включая nonprimary variants; known invalid исключает весь block, unknown required completeness оставляет unavailable. Нельзя достраивать pair из разных attempts или fallback на часть external-invalid попытки. Ранее исключённые attempts, unstarted slots и все individual audits сохраняются; их callback labels не доказывают scientific exclusion. `descriptive_attempt_selected` отдельно от исходного verifier `analysis_selected=false`.

Pairs — S1 delay E01/E05a: H1/H2 DAE/no_age, H3 DAE/Peak. Сверяются exact common config/load, plan/template, job labels/cell/block/seeds/order stratum/phases; block seeds соответствуют protocol2. Metadata agreement не source attestation. Descriptive paired effects допустимы с unknown provenance, но pair_identity_verified/source_verified/precision_evidence_verified и все scientific eligibility остаются false.

Expected block IDs/n берутся из полного captured plan:2001–2010 либо2001–2020. Missing/invalid/unselected primary blocks остаются в coverage; summaries всего соответствующего comparison null, без bootstrap по удобному subset. Plans/template hashes across roots должны совпадать; duplicate batch/run/project ID, cell/block или overlapping raw roots rejected. Structural failure supplied batch не скрывается исключением этого input из inference.

Все6H1/H3 variants используют одни blocks и общий bootstrap seed. `required_numeric_rule_satisfied` объединяет nominal и nominal quantization; `boundary_sensitive` показывает изменение решения на left/right conditional boundaries, `all_boundary_numeric_rules_satisfied` сохраняет дополнительный numeric diagnostic. H2 требует nominal/conservative native rule; неизвестная δ не подставляется. Ни один numeric pass не научный вывод. Per-run connection/full-call companions сохраняются.

Limits: per-batch event/file/byte budgets и общий byte budget с128roots. Raw streams обрабатываются по одному run, в output только reports/summaries/configuration metadata. Go test exporter и Python fixture materializer создают явно synthetic raw в новой директории; исходные artifacts не дописываются. Проверки whole-attempt/nonprimary failure/zero-dispatch/coverage/metadata/late mutation обязательны. T17/AC12 остаются открыты до external proof/measurement eligibility, stabilization/censoring, immutable CLI и figures.
