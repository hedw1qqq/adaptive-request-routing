# ADR0032 — multi-domain runtime/resource verification

15.10.2026. Scoped senior-architect plan перед реализацией, продолжение ADR0028–0031. Public API1/protocol2/policy semantics неизменны. Модули: новый offline scripts.runtime_resources, integration scripts.verify_run и focused fixtures. Нового collection backend или production dependency это решение не добавляет.

## Контракт и доказательства

Verifier повторно использует app/engine/environment auditors и связывает их с normalized config, compose.json, creation ledger, settings, startup diagnostics и producer binding. Все ожидаемые app и supplementary targets обязательны, нельзя удалить component вместе с samples и получить pass. Проверяются observed image/container IDs, requested CPU/memory/GOMAXPROCS против config/spec, startup config digest, actual app GOMAXPROCS/effective cpuset/memory limit, engine memory limits, kernel/CPU count/RAM/cgroup domain согласованность. Counters app и cgroup не складываются и не переносятся через boot/generation. Requested HostConfig не выдаётся за effective affinity/GOMAXPROCS auxiliary processes.

Результат содержит separate runtime/resources/resource_coverage gates, reasons, component facts и sampling support. Missing evidence → unknown; имеющееся противоречивое evidence → fail. Runtime environment включает unobserved virtualization/power/isolation, поэтому текущий backend не может подтвердить full machine gate. Resources явно перечисляет supplementary effective affinity/GOMAXPROCS как not_observed; изменение этого требует нового measurement backend/ADR, не ручного заполнения raw. Science/source/precision/completeness независимы, research_results/H1/H2 false.

## Sampling coverage policy v1

Policy ID runtime_resources_v1 закрепляется commit; её JSON projection и SHA256 входят в derived report, а до main — в freeze. Это engineering sampling criterion, не теорема о непрерывной нагрузке или precision.

Measurement window берётся из conditional lower/upper producer binding, warmup и duration receipt. Для переноса его в общий monotonic receipt domain RunCompose до producer/forwarder сохраняет producer-clock-origin.json: schema/protocol/kind/run, receipt_origin_utc, host_launch_utc, launch_offset_ns (launch.Sub(runStarted)), research_results=false. Wall UTC служит binding identity, не арифметикой интервалов. Conditional envelope [launch_offset+lower+warmup, launch_offset+upper+warmup+duration] покрывает всю conditional uncertainty. Legacy без origin даёт coverage unknown, нельзя восстановить monotonic offset вычитанием wall UTC. Пока absolute clock_error_bound_ns null, window явно conditional_model; это не абсолютная accuracy. App observation имеет support [sent_offset_ns, received_offset_ns], Engine observation — [started_offset_ns, finished_offset_ns] (включает ownership checks). UTC сервера не используется как точные runner offsets.

Для component нужны наблюдения одного boot/generation, целиком до начала и после конца measurement window. Между ними worst-case gap = next.support_end − previous.support_start; bound2×configured observation interval (допускает один пропуск только в пределах этого bound). Отсутствующий bracket, большой gap или смена generation → unknown с фактическими offsets/counts. Нет interpolation, усреднения CPU через reset или fake zero. Разрешённые process transitions отмечаются отдельно и не превращают missing terminal counters в known cost; O08/segmented cost остаётся явной границей. Functional/pilot/main используют один criterion; functional unknown допускает диагностику, main scientific acceptance требует свои остальные gates и зарегистрированную machine/precision policy. Порог не меняется после просмотра main data.

Sampling pass подтверждает лишь этот дискретный criterion при declared clock model, не отсутствие observer effect, continuous CPU isolation или научную пригодность. Полный machine/resource pass не выводится из sampling pass.

## Checklist и проверки

1. Fixed synthetic complete/bracket/gap/generation/type/target/config/resource/domain fixtures; positive criterion и negative mutations.
2. Actual existing normal/fault/interrupt raw повторно проверить offline, без backfill/новых нагрузочных runs. Corrupted copy с пересчитанным SHA должна fail semantically, original неизменен.
3. General verifier сохраняет legacy unknown, contradiction fail и независимые gates; Python full suite. Pure Python change не требует повторения Go/race, если Go не меняется.
4. Один fresh whole-boundary review готового milestone; meaningful corrections проверять regression tests. Status/handoff/Issue15/Project, commit/push/CI. T15 не закрывается: canonical manifest/native-batch/index и оставшиеся измерительные prerequisites обязательны.
