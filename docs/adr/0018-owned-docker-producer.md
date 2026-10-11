# ADR 0018 — owned Docker generator lifecycle

11.10.2026. Scoped senior-architect plan для T14. Дополняет ADR0012/0016/0017; protocol2, публичный routing и HTTP/schema1 contracts не меняются. Полный scope T14/T15 сохраняется.

## Границы и контракты

`StartDockerProducer(ctx, DockerProducerOptions)` принимает explicit local Docker context/project/run, full container ID, expected image ID, command timeout, stdout byte budget, raw writers, bounded Record и RecordState callbacks. Caller создаёт **fresh created** generator заранее, после initial ACK запускает adapter; adapter не создаёт/удаляет ресурсы и не запускает Compose. Родитель имеет deadline. Service=generator/role=generator, regular Compose labels, restart=no, restart_count0, TTY/AutoRemove=false, json-file без rotation. Command фиксирован: k6 run с пустым explicit /data/k6-config.json, pinned observation flags и /work/load/workload.mjs; ARR_LOAD_PLAN/mount/config provenance проверяет creator/general runner. Image ID здесь не доказывает digest/версию/source hashes.

Reuse command/fingerprint/neutral inspect primitives OwnedDocker, но отдельная generator validation: fresh created и нулевые StartedAt/FinishedAt. Никакой адаптации generator под replica ProcessControl или NativeProducer. Уважать bounded inspect output, exact fields, local endpoint и pinned daemon identity; Env/credentials не собирать. Initial state recorder success обязателен до первого Start. Start один раз по full ID, exact reply; затем принять и сохранить nonzero StartedAt generation. StartedAt диагностический marker, не measurement anchor.

После verified Start читать `docker container logs --follow <full ID>`: fresh created гарантирует отсутствие прежних logs, json-file сохраняет startup bytes до подключения reader. Это CLI только для чтения. EOF/CLI exit проверяются against verified container exited/exit_code0 и той же generation; premature reader exit, duplicate/malformed/missing summary, unknown state или IO overflow invalidates execution. Existing bounded producerStream используется без ослабления schema/run/order/count gates. Source receipt остаётся monotonic host observation до artifact IO. AwaitAnchor one-shot отвергает известный failed producer; Wait context только наблюдает; Close/parent cancel прекращают read CLI и **отдельно** останавливают owned generator, joins reader до возврата.

После возможного dispatch ошибки/отмена используют отдельный cleanup deadline<=30s и проверяют тот же context/daemon/ID/project/run/image/generation перед stop --timeout0 и после него. Переиспользование parent canceled context не должно делать cleanup невозможным. При ownership/daemon/generation mismatch мутация запрещена; возвращать error/unknown cleanup, не утверждать отсутствие работающего контейнера. Successful Close означает joined reader и observed exited, не физическую completeness научного run. Повтор Start/recreate/retry и удаление raw запрещены. Последующее resource deletion принадлежит verified creator общего runner.

RecordState сохраняет created/started/final observations; failures до Start предотвращают launch, поздние failures отменяют producer и требуют stop/join. Callbacks обязаны ограничивать IO. Lifecycle state/result опубликованы через закрытый done channel; final snapshot берётся readonly из daemon либо из независимой записи. Запись raw/files/hashes/seal остаётся owner/general runner/T15.

## Риски и следующий стык

Docker log buffering/CLI overhead не accuracy evidence; потеря/rotation logs или изменённая generation запрещают успешный lifecycle. Docker outage может оставить неизвестный процесс; не обходить ownership checks ради cleanup. Bound stdout защищает host memory, но daemon log storage и resource budgets проверяет общий runner. Read CLI может начать после короткого successful container exit; historic logs всё равно обрабатываются полностью. Отмена не создаёт фиктивные summary/client rows.

Container clock receiver/private-network routing и три owned setup probes — отдельный следующий стык; passive ARR_ANCHOR без probes не допускается в Controller.RunProducerEvents и не заменяет H1 timing gate. Сейчас adapter проверяет Docker lifecycle/stream, не подтверждает measurement phase/precision/scientific eligibility. Полный Compose creator/run/collect, resources/repeats, O08 и T15 seal ещё требуются; T14 не закрывать по adapter tests.

## Checklist проверки

- RED→GREEN: new options/API; fresh/foreign/image/TTY/rotation/command/reused-state negatives до Start; initial recorder failure без мутаций.
- Fake daemon/stream: successful complete, parent/Close cancel, observer timeout, already-known failed source, malformed/count/storage errors, nonzero generator, premature logs EOF, generation/daemon changes, start reply uncertainty и cleanup evidence; один Start, только full owned ID.
- Native Docker/k6: fresh read-only bounded container из pinned image, actual source/client/summary parsing и exit0; отдельный fresh live cancellation, Record/RecordState errors и stop verification. Raw/structured events сохраняются, independent Python schema/count/raw audit.
- Linux race и Go contracts/vet/build; CI opt-in real fixture и обновление interfaces/tasks/handoff/status с фактическим evidence. Научные выводы не делаются; не допускается скрытая подмена clock binding.
