# ADR0040 — независимые provenance checks в аналитике

Принято21.10.2026; продолжение ADR0038/0039 и scoped analysis-plan. Scientific endpoints/protocol2/API1 не меняются.

Batch input descriptor дополнительно допускает existing `source_evidence`, `registration_evidence_root`, `compiler_evidence`. Никаких supplied reports/booleans approval. Existing verifier выполняет source/registration/compiler checks; per-run calculator получает те же source options. До создания compiler capture проверяются **все** descriptors: output fresh, parent существует, output disjoint со всеми raw/proof/reference roots и другими captures. Repo Git object access не делает весь checkout запрещённым output parent: ignored tmp вне captured roots допустим.

Перед возвратом результата successful source observations повторно bind_source и полностью сравниваются; compiler/reference late guards переиспользуются. После guards повторяется полный raw inventory. Known late contradiction запрещает результат. UNKNOWN/FAIL не повышаются при отсутствии evidence; failed captures сохраняются для диагностики, не используются как cached input. Immutable publisher обязан повторить эти проверки после staging/fsync.

Root provenance gates и source flag описывают только доказанное происхождение. Mixed known source commits → FAIL; no runs не даёт vacuous source PASS. Pair provenance требует source/compiler/alignment/registered-plan/reference chain и actual matched pairs; pure numerical paired DTOs остаются unverified calculators. Known supplied-proof failure блокирует summary, не стирая individual reports. Registered metadata/reference integrity не pilot validity, freeze approval, measurement accuracy или scientific result.

Precision/fault-clock bound, sample/measurement validity, scientific freeze и H1/H2/H3 eligibility на этом шаге не подтверждаются. Native δ остаётся unknown. Positive unit proof aggregation — тест логики, не измерение или attestation искусственных workload данных. Actual checks отдельно используют committed source compiler и ранее сохранённый source-bound functional run.
