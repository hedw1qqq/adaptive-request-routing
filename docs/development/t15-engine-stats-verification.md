# T15 — owned Docker Engine stats и supplementary collection

15.10.2026. Реализованы client/decoder и periodic supplementary collection по [ADR0031](../adr/0031-owned-engine-stats.md). Ниже отдельно приведены evidence первого transport milestone и последующего RunCompose sampler. Full runtime/resource coverage verifier ещё требуется; T15 остаётся In Progress.

## Проверенное поведение

Клиент использует закреплённые context/daemon и локальный Unix socket либо Windows named pipe через go-winio v0.6.4. API выбирается в пределах actual min/max и зарегистрированного диапазона1.44–1.51. Только `/version`, versioned `/info` для ID и exact registered stats paths. Redirect/proxy/retry запрещены. Один stats-запрос, bounded timeout/body; до и после него проверяются daemon, full container ID, image, role, run и expected generation. Ошибки сохраняют bounded raw, но не создают measurement.

CPU/throttling ns переводятся в секунды; memory usage/limit остаются байтами cgroup. Memory usage включает cache и не называется process RSS. Missing counters сохраняются null+reason. Engine API body допускает отсутствие optional id: значение response_id остаётся null+field_unavailable, identity проверяется по зарегистрированному пути и ownership snapshots. Это наблюдение не повышает global runtime/resource/science flags.

## Actual fixture

`tmp/t15-engine-stats-v2-20261015`: TestComposeOwnerLive PASS125.65s. Созданы9owned services/3networks,8services запущены, generator намеренно остаётся fresh/created. Два прохода по generator/clock-relay/prometheus/grafana дают8JSONL records:6running observations и2explicit not_running без stats query. Payload SHA256 `59f257fd1955be05154f80f2112d231efb3fd87ee56ee80941821741540e8ced`.

Independent `tests.compose_owner_check --verify-daemon` проверил hash, порядок/число records, raw-проекцию, target IDs из creation ledger, image IDs из settings snapshots, run/context/daemon/role, generation и неубывание cumulative counters между двумя observations. Verified removal ledger и actual daemon queries подтвердили cleanup. Running rows имеют неизвестный optional response_id; raw не исправлялся. Scientific results отсутствуют. Worktree-built fixture не выдаётся за committed full-source-chain proof.

Предыдущие `tmp/t15-engine-stats-20261015` и `tmp/t15-engine-stats-diagnostic-20261015` завершились FAIL из-за предположения об обязательном body id; diagnostic raw показал HTTP200 с отсутствующим optional id на Docker28.3.2/API1.51. Исправлен contract decoder, failed runs не backfilled; cleanup отдельно проверен. Первый failed run не сохранял raw failure, live fixture теперь пишет engine-stats-failed.json перед Fatal.

## Проверки

Windows full Go tests/vet/build и Linux full race/external consumer PASS. Python139tests PASS. Негативные проверки покрывают foreign identity/generation, bool/negative/fractional/overflow counters, duplicate/malformed/oversized JSON, unsupported API, redirects/status/cancellation, remote/traversal endpoints. Python дополнительно отвергает guessed response_id, чужой ledger ID и регресс cumulative CPU даже при пересчитанном SHA и согласованной raw-проекции. Fresh read-only boundary review transport/decoder/live contract: P1/P2 не обнаружены. Diff/format changed Go files PASS.

CI предыдущего environment milestone5f80daff/38639792801 terminal SUCCESS; CI текущего commit проверяется после push отдельно. Private ignored raw каталоги не публикуются в Git.

## Приёмка после transport milestone

Step2 serial supplementary loop и его stream audit реализованы в следующем разделе. Полная приёмка T15 ещё требует full runtime/resource coverage verifier, canonical manifest, native/batch integration и per-attempt index. Работающий stats client или sampler не заменяют эти пункты.

Повторная offline проверка: `python -m tests.compose_owner_check --input <fixture-directory> --verify-daemon`. Live fixture запускается через TestComposeOwnerLive с новым ARR_COMPOSE_OWNER_FIXTURE_DIR и pinned ARR_COMPOSE_APP_IMAGE; использованный каталог не переиспользовать.

## Step2 — periodic collection, 15.10.2026

RunCompose теперь сохраняет engine-collection.json, engine-probes.jsonl, engine-resource-samples.jsonl и engine-summary.json. Serial initial/periodic/final loop имеет fixed-grid cadence, skips вместо catch-up bursts, bounded query и cancellation/join до teardown/hashing. Targets и auxiliary generations immutable; generator publication atomic (created/busy/verified generation), owner map не читается из sampler goroutine. Cgroup CPU/memory отделены от app process samples; RSS/host load здесь null+not_observed. Recorder или реальный transport/ownership error отменяет producer.

Fresh boundary review нашёл2P2 lifecycle races. Stale created read через own Start воспроизведён RED и исправлен: changed publication + running before без HTTP становится explicit unavailable transition, external/unpublished running остаётся ошибкой. Natural generator completion running(G)→exited(G) сохраняет raw с generation_stopped/null values, без retry; foreign generation/auxiliary stop остаются fatal. Детерминированные tests покрывают оба перехода, cancellation/in-flight join, unavailable без fake zero, fatal recorder и slow-read skips. Python проверяет closed schema/types, raw/projection/reasons, pair/order/offset/counts, ledger/images/endpoint/API/generations и cumulative counters.

Actual normal `tmp/t15-engine-collection-normal-20261015`: PASS182.74s,385clients/53hashes,16engine probes/6unavailable/6skips. В том числе1generator values,1start transition,2not_running; cancelled in-flight reads остаются unavailable. Independent raw/hash/ledger/settings/paired/counter audit и actual cleanup PASS. Generator390planned/385actual/4drops/gap1 правильно FAIL, run quality-invalid. Scope engine_stream_consistency остаётся unknown при unavailable/optional response_id; global runtime/resource/science flags false.

Actual faults `tmp/t15-engine-collection-faults-20261015`: PASS203.92s,900clients/53hashes,24engine probes/5unavailable/21skips. Degrade/recover/stop/start ACKs проверены; generator900planned/900actual/0drops/gap0 PASS. Independent engine/app/environment/raw/timeline/cleanup проверки согласованы. General events gate unknown по attempted_router_without_physical после process fault; physical boot audit отдельно PASS. Это сохранённое ограничение completeness, не научный результат и не основание для eligibility.

Actual interruption после lifecycle fixes `tmp/t15-engine-collection-interrupt-20261015`: PASS169.50s,43clients/52hashes,8engine probes/4unavailable/2skips. Summary cancelled, receipt aborted; callbacks joined, raw+partial receipt сохранены, actual cleanup PASS. General integrity PASS/execution FAIL/engine consistency unknown — ожидаемая классификация прерванного run. Worktree image/runner fixtures не заменяют committed source proof.

В отдельной копии `tmp/t15-engine-corrupt-isvjfjcw` cgroup memory подставлена в RSS, reason удалён и receipt checksum пересчитан. Integrity PASS, engine_collection FAIL; original повторно проверен и не изменён. Hash equality не подменяет semantic audit.

Windows full Go tests/vet/build, Linux full race/external consumer и focused final Engine race PASS; Python143tests PASS. Diff/format PASS. Commit8eb4ec98/CI38717742752 (step1) all3SUCCESS. Hosted CI step2 проверяется отдельно после push. Два stream-consistency scopes ещё не являются full interval coverage/resource gate. Следующая работа: заранее определить и реализовать full multi-domain runtime/resource coverage verifier, затем canonical manifest/native-batch/per-attempt index; T15 остаётся In Progress.

Повторение actual run audit: `python -m tests.compose_run_check --input <run-directory> --mode normal --verify-daemon` (interruption: mode interrupt). General report `python -m scripts.verify_run --input <run-directory>` сохраняет failed generator/execution gates. Старые capture без engine files дают legacy unknown, partial новый capture отклоняется. Raw fixtures остаются private/ignored.
