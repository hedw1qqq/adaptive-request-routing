# ADR 0037 — source-bound compiler audit для batch и canonical envelope

19.10.2026. T15; scoped [план](../architecture/plan-provenance-plan.md). Public routing/HTTP API1 и исследовательский protocol2 не меняются.

## Решение

Pure replay ADR0036 не доказывает, какой compiler его выполнил. Optional Python bridge проверяет committed Git tree/snapshot, build и runner proof payloads, toolchain.lock.json, native Go SDK hash/version/platform и runner buildinfo. Затем собирает **новый** executable из проверенного snapshot с прежними build flags и требует совпадения SHA/buildinfo с runner proof. Только этот новый executable исполняет reproduce-batch; сохранённый supplied runner не запускается. Stored argv — проверяемые данные, не команда для исполнения.

Fresh verify_batch передаёт bridge текущий проверенный join: exact batch-inputs.json/schedule и все назначенные run IDs/coordinates. Ответ production compiler обязан совпасть по full plan/schedule и каждой ordered JobResolution, без пропуска первой/второй попытки или добавления jobs. Zero-dispatch поддерживается как пустой список resolutions. Для nondefault E09 нужен explicit registration evidence root с independently checked selection/raw references. Второго planner на Python нет.

Контракт Python: optional compiler_evidence={repo,build_root,runner_root,output,go?} в verify_batch/audit_and_publish_batch/seal_batch_run. CLI audit/seal-batch добавляет all-or-none --compiler-build-root/--compiler-runner-root/--compiler-output; optional --compiler-repo/--compiler-go выбирают repo/SDK. Без опций нет новых subprocess. Storage-only verify и standalone seal эти опции не принимают. Output fresh, вне raw/build/runner/references и destination; parent существует. Cached report/output не заменяет fresh capture.

## Gates и ограничения вывода

- compiler_reproduction PASS подтверждает source-bound replay данного captured plan/schedule/assigned resolutions. compiler_source_verified относится только к этому compiler; runtime/resource/precision/research/H1/H2 false.
- plan_provenance PASS требует compiler PASS, registered kind, prepared_inputs PASS с exact registration metadata и registration_reference_integrity PASS. Budget plan остаётся UNKNOWN даже при воспроизведении. Ошибка compiler или позднее изменение его inputs/references даёт FAIL.
- registration_inputs — прежний gate, для pilot references сохраняющий UNKNOWN до независимой оценки pilot validity. Он не блокирует проверенный compiler provenance и не повышается по SHA. Фактическое качество pilot/selection, main freeze и precision проверяются отдельно.
- compiler_run_source_alignment сравнивает compiler commit только с уже доказанными run source bindings: несовпадение FAIL, missing/zero runs UNKNOWN, все известные matching bindings PASS. Compiler commit не заполняет отсутствующий runtime commit.
- Batch index и verify_envelope подтверждают storage integrity. Known identity может попасть в unsealed projection при остальных blockers; compiler PASS не создаёт scientific manifest.

## Состояние, бюджеты и поздние guards

Compiler capture содержит exact inputs, requests, rebuild intent/buildinfo, executable, bounded build/replay logs и compiler-replay-provenance.json с nonrecursive file hashes. Individual commands: build≤300s, replay≤60s, stdout replay≤64MiB, stderr≤8MiB; aggregate completed capture≤256MiB/32 files. Это проверка retained output, не OS disk quota. Raw и external references имеют отдельные прежние limits. Missing prerequisite сохраняет UNKNOWN diagnostics, contradiction/IO/rebuild mismatch — FAIL.

После replay повторяются source/proof/SDK/raw/reference checks. Audit finish и publication после staging verification/fsync проверяют source dependencies и hashes/members capture. Late mutation отменяет publication; исторический capture не переписывается. Model assumes completed immutable evidence и trusted host/SDK. Это не аттестация против writer, способного подделать все proofs/SDK/OS; официальный supply-chain trust SDK не выводится из локального SHA.

## Проверка и последствия

Unit contracts проверяют source/binary/proof/rehashed-intent corruption до execution, wrong rebuilt binary, full response/request mismatches, late raw/SDK/capture/reference mutations, CLI all-or-none и missing source alignment. Actual checker tests.source_compiler_check использует committed build/runner evidence и Go-emitted budget/default/pilot fixtures, fresh batch index/canonical seal, isolated corrupt runner, late response mutation и cached-output rejection. CI переиспользует свои committed proofs; workloads не запускаются этим checker.

Ревью выявило P2: legacy registration_inputs UNKNOWN ошибочно блокировал pilot plan provenance. Actual replay regression воспроизведён до исправления; pilot quality оставлен отдельным UNKNOWN. Дополнительный RED→GREEN test запрещает сохранять compiler/plan PASS при позднем reference failure. Команды и фактические результаты — [evidence](../development/t15-source-compiler-verification.md). T14/T15 остаются In Progress до всей приёмки.
