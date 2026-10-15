# T15 — multi-domain runtime и sampling coverage

15.10.2026. [ADR0032](../adr/0032-runtime-resource-verification.md) реализован в scripts.runtime_resources и общем scripts.verify_run. Runtime, resources и resource_coverage — три отдельные gates. Они не повышают source/precision/completeness/H1/H2/science и не заменяют canonical seal. T15 In Progress.

## Что проверяется

Verifier переиспользует app/Engine/environment auditors, затем связывает полное множество компонентов с config, compose, creation ledger, settings, startup/config hash, image IDs и producer binding. Доступные effective app affinity/memory/GOMAXPROCS проверяются против config; Engine memory limit — против settings. Kernel/CPU count/RAM/cgroup domain сверяются с Linux engine, а не Windows runner. Endpoint/context/daemon/server API обязаны совпадать между domains; inner Engine duration не превышает outer monotonic support.

Requested auxiliary affinity/GOMAXPROCS не объявляются observed: текущий backend их не измеряет, resources unknown содержит конкретные имена отсутствующих facts. Runtime unknown отдельно содержит ненаблюдавшиеся machine fields. Source identity и checksum не заполняют эти пробелы.

RunCompose сохраняет producer-clock-origin.json с launch.Sub(runStarted) до producer/forwarder. Conditional measurement envelope строится из этого offset + lower/upper clock bounds + warmup/duration. Wall UTC участвует в identity matching, но не в арифметике интервала. Legacy без monotonic origin остаётся unknown; raw не backfilled.

Policy runtime_resources_v1, SHA256 `f2bd1a879ea1656396b4a1b8f0e1ad5fbb9ccea84a3052a8db690dc8b73ebb7a`: conservative brackets, bounded support intervals, worst-case gap≤2×configured cadence, без interpolation и cost через generation reset. Это engineering sampling criterion при conditional clock model. Не доказательство абсолютной accuracy, continuous isolation или отсутствия observer effect; абсолютный clock bound остаётся null.

## Actual evidence

Новый `tmp/t15-runtime-resources-normal-20261015`: TestRunComposeLive PASS185.61s,388clients/54payload hashes/cleanup verified. Origin offset85020797700ns. Conditional measurement envelope88998970200–92013467100ns относительно receipt start; absolute clock error bound null. Independent raw/identity/timeline/paired/semantic-negative/daemon cleanup checks PASS в заявленных scopes.

Engine collection16probes/7unavailable/5skips. Generator390planned/388actual/1drop/gap1 правильно FAIL. Runtime unknown по7machine facts; resources unknown по auxiliary effective affinity/GOMAXPROCS и отсутствующим running generator observations; coverage unknown по brackets/gaps. Worst-case observed gaps для доступных components примерно9–12s при configured1s. Это diagnostic evidence недостаточной sampling coverage на данном стенде, не научный результат и не повод повышать post hoc threshold. Resource criterion не ослаблен ради этого fixture.

Предыдущие normal/fault/interrupt ADR0031 raw повторно проверены без изменений. Они дают legacy monotonic_origin_not_observed; interruption дополнительно сохраняет execution FAIL и non-closed summaries. Degradation/stop/start timeline отмечается в report, но missing cost/terminal counters не заполняются предположениями.

В отдельной копии `tmp/t15-runtime-corrupt-x9iiplek` изменён settings.memory_bytes и пересчитан receipt SHA. Integrity PASS, runtime/resources/coverage FAIL; original повторно проверен и не изменён. Semantic consistency независима от hashes.

## Regression и review

Синтетические sampling tests: complete brackets/gap boundary PASS, missing brackets/large gap/generation reset UNKNOWN, uncertain intervals не заменяются midpoint, bool/backward bounds rejected. Actual checker выполняет in-memory mutations, включая самосогласованную raw CPU-domain подмену, согласованное удаление target/probes/samples/counts, config/startup/settings/endpoint/warmup/origin mismatch. Эти mutations работают в hosted actual fixtures, не требуют ignored локальных данных для CI.

Fresh whole-boundary review нашёл2P2: cross-domain server API mismatch принимался, oversized inner duration не проверялась против support. Добавлены regressions и проверки; RED→GREEN actual checker, focused Engine tests PASS. Новые origin и metadata не создают научную eligibility.

Windows Go tests/vet/build, Linux full race/external consumer и Python147tests PASS. Diff/format changed Go files PASS. CI предыдущего0035982/38719734615 all3SUCCESS. Новый hosted CI проверяется отдельно после push.

## Команды и следующий шаг

`python -m scripts.verify_run --input <owned-run-directory>` выводит новый derived runtime_resources report и отдельные gates; status fail сохраняет nonzero exit. `python -m tests.compose_run_check --input <directory> --mode normal --verify-daemon` проверяет actual artifacts и semantic mutations (mode interrupt для aborted fixture).

Следующая задача T15 — canonical manifest/seal с явным отказом при отсутствующих обязательных machine/source/runtime/precision facts, затем native/batch integration и immutable per-attempt index. До main также нужны достаточная cadence/capacity и actual missing machine/resource facts; их нельзя заменить requested HostConfig, wall-clock inference или ручной правкой raw. T16/T19 должны фиксировать measurement policy и реальные prerequisites до main; длительная confirmatory-серия требует отдельного бюджета.
