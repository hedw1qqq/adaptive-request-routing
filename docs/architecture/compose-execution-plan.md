# План T14 — общий Compose execution

> Inline implementation по executing-plans, main явно разрешён goal. Один fresh whole-diff reviewer после исполняемой границы, без implementer subagents. Source of truth: ADR0021 и готовые ADR0011–0020.

## Порядок и модули

1. **Pure deployment:** internal/experiment/compose_deployment.go/test — JSON Compose spec, exact service projections, pinned images, three networks, resource requests, deployment-only CLI, placeholder token, stable admin bindings. RED→GREEN + actual `docker compose config` на generated spec; не запускать generator этим тестом.
2. **Owned creator:** compose_owner.go/test — context/daemon fingerprint, real Compose create/start, full IDs/partial ledger, image/network/mount/port/resource inspection и conservative cleanup. Bounded CLI IO; independent cleanup context; никаких global prune/down чужого project.
3. **Coordinator:** compose_run.go/test + cmd/experiment/compose_run.go — RunCompose/CLI один run, initial ACK, owned producer/clock/forwarder/timeline, failure cancellation/joins, graceful stop и raw collect. Расширить runArtifacts whitelist только предусмотренными payload именами; no arbitrary path writer.
4. **Actual fixture и collector:** compose_run_live_test.go + Python audit — реальные non-default service config и generator, state/stop-start/interruption, boot/sequence/counts/hash/resource evidence, unresolved cleanup negatives. Все научные flags сохраняются отдельно от execution status; затем общий T15 seal/completeness.
5. **Batch/repeats:** reuse canonical jobs/order, whole-block repeat/new IDs, two-invalid guard, preflight time/storage authorization. Full fixture/scope review, CI exact commit, docs/Issue/Project evidence.

## Validation и ограничения

Нельзя сокращать реализацию до native/caller-owned или state-only общего пути. Полный конечный scope включает stop/start, owned Compose provenance/resources, run/collect, interruption и repeats. Отдельные small commits допустимы, но T14/AC08 остаются открыты до всех критериев. Confirmation study не запускается; калибровка/limited pilot допускаются только после измерительных prerequisites.

- [x] Pure builder RED→GREEN, Compose config validation.
- [x] Creator и ownership/HostConfig requests/cleanup tests, actual fresh containers; runtime resource proof отдельно открыт.
- [ ] Run/collect API+CLI, producer/forwarder/timeline lifecycle.
- [x] Actual state/process faults+interruptions и independent raw audit; scientific completeness отдельно T15.
- [ ] Serial jobs/repeats и invalid log.
- [ ] Full tests/race/external consumer/Python/CI, whole-diff review, docs/status/GitHub sync.

Ledger start: defb60e / CI38229551889 all3success, service config milestone завершён, предыдущий goal turn — progress. Общая execution граница на старте этого плана ещё не реализована.

Ledger12.10: builder и базовый owner исполняются; actual9services/3networks/8starts/fresh generator и independent cleanup audit прошли. Failed runs/recovery не смешаны с passing data; [evidence](../development/t14-compose-owner-verification.md). Resource/readiness/actual membership checks и общий coordinator остаются следующим шагом. Whole executable-boundary review предусмотрено после интеграции, до закрытия T14.

Ledger дополнение: VerifySettings + readiness helpers прошли pure/race/actual Docker/Python checks; clock endpoint path regression RED→GREEN. HostConfig и Env requests не заменяют runtime/cgroup/source proof. Next: coordinator startup/boot/ACK/owned producer+clock/timeline joins и collection, затем process faults/repeats.

Ledger12.10 single-run API: normal390, state/process-fault900 и parent-interruption188 actual client events; retained raw hashes/strict startup/bootstrap/timeline и independent daemon cleanup audit прошли. API/collector готова к review; CLI/batch/repeats/T15 не закрыты. [Evidence](../development/t14-compose-run-verification.md). Предыдущий goal turn и текущий — progress, не no-progress. Первый fresh review usage-limited, повтор запрошен; без результата не утверждать review passed.

Ledger review: fresh reviewer вернул три P2 (collector budget vs cleanup, external generation, lost typed writer IO). Все исправлены с negative tests RED→GREEN; adopted planned generation проверяется отдельно от initial owner generation. Actual post-fix race fault run запущен в новом каталоге; ждать тот же handle, не перезапускать по observation timeout. T14 остаётся IP.

## Следующий scoped шаг: CLI

`experiment run-compose` в cmd/experiment/compose_run.go вызывает готовый RunCompose. Required flags: resolution/output/context/app-image/purpose=functional/aux-cpus. Source-root default current checkout; images из strict infra/images.lock.json (schema1/linux-amd64/pinned references), UID/GID default host nonroot либо65532. Timeout/Admin/Docker/Cleanup/payload budget остаются явными bounded options. Project — независимый random12hex, ports — одновременно зарезервированные distinct loopback ephemeral listeners, release непосредственно перед RunCompose; bind race invalidates без retry. Auxiliary memory/GOMAXPROCS deployment-only, не заменяют requested app config.

LoadComposeResolutionFile использует общий strict file decoder и Compose validator, а существующий native loader сохраняет state-only validation. Не фильтровать process events. CLI outer output receipt и nonzero error совместимы с signal-aware main; preflight error не создаёт artifacts. Tests: invalid flags/lock/aliases/purpose до IO, loader process events+tampered resolution, held unique ports, compiled CLI actual owned run+SIGINT partial raw и independent Python audit. Модули: run.go (factor decoder), cmd/experiment/main.go+compose_run.go/tests, live fixture mode для compiled command, docs/CI. Главные риски: alias/duplicate JSON fields, port races, source/image false provenance, lost cancellation receipt; guards выше сохраняют flags=false. После этого serial jobs/repeats; общий scope не сокращается.

Ledger CLI: implemented и local actual normal383/SIGINT68/POSIX fixed390 проверены; Python raw/hashes/cleanup audits passed. POSIX private Prometheus config defect воспроизведён и исправлен отдельным a92d754; exact CI38268401743 all3success. CLI hosted suite расширена, статус проверять по её отдельному commit. Предыдущий goal turn — progress. Далее step5 batch/repeats/invalid guard/T15; ни scope, ни completion criteria не сокращены.

Budget follow-up для step5: фиксированный native receipt reserve16KiB может оказаться мал для SHA map при максимальном membership128/длинных IDs. До утверждения общего budget preflight проверить worst-case receipt capacity без запуска128containers; обеспечить достаточный reserved space либо bounded preflight rejection. Основной protocol2N4 проверен; не приписывать этому proof произвольного N. Umask077 input permissions regression исправлен с Linux RED→GREEN.

Scoped receipt correction: runArtifacts получает private reserve, native default16KiB неизменён. Compose reserve=16KiB+512×N (1..128), budget должен быть больше reserve и проходить прежний range; отказ до directory. Payload writer и atomic receipt используют один reserve. 512/member покрывает два максимально длинных log hash entries с запасом; baseline16KiB покрывает fixed payload names/metadata. Worst128 serialization и заполнение payload до границы проверяются synthetic test без Docker. Научные/schema flags и файлы raw не меняются.
