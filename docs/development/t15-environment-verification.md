# T15 — engine и runner environment

14.10.2026. [ADR0030](../adr/0030-run-environment-observation.md), следующий слой [runtime evidence plan](../architecture/runtime-evidence-plan.md). RunCompose сохраняет environment-before.json до arrivals и environment-after.json после collector join до collect/cleanup/hash. Teardown capture использует independent bounded context и остаётся доступным при parent cancellation. Global runtime/resource/precision/completion/science gates не повышены.

Docker фиксированные info/version templates и Compose version --short проверены по официальным источникам ADR и фактическим CLI outputs. Сохраняются bounded exact raw bytes, typed projection и endpoint hash/context/daemon binding, без full dumps/Env/hostname/user paths. Windows runner использует fixed native version/memory APIs и bounded CPU registry value; Linux переиспользует fixed proc reader. x/sys v0.48.0 уже закреплён в go.mod/go.sum, теперь direct import; версия не обновлялась. CPU count scope указан явно; nullable virtualization/power/isolation не выводятся из имени OS или ядра.

## Actual functional evidence

Normal `tmp/t15-environment-normal-20261014`: PASS180.051s, 390clients/49payload hashes, generator390planned/390actual/0drops/gap0, cleanup verified. Independent raw/configuration/identity/timeline/clock/physical audit PASS; environment gate unknown только по7 explicit unavailable fields, app collection unknown по1cancelled probe (15total/7skips). Source/runtime/precision/completion остаются unknown, science false. Image содержит ранее проверенный reader, runner собран из worktree: committed full-source-chain proof для этого fixture не заявлен.

Engine reports Linux, kernel5.15.167.4-microsoft-standard-WSL2,12logical CPUs/16608575488RAM bytes, cgroup1/cgroupfs, Docker client/server28.3.2, Compose2.38.2-desktop.1. Runner reports Windows amd64/Go1.27.2, kernel10.0.26200, available logical CPUs12/GOMAXPROCS12, CPU name AMD Ryzen5 7500F, RAM34025402368bytes. Before/after projection и ownership согласованы. Это наблюдаемые значения разных domains, не подтверждение main-machine isolation, virtualization configuration или precision.

В отдельной копии `tmp/t15-env-corrupt-y3i1p1rb` изменён after runner RAM и пересчитан receipt checksum: integrity PASS, environment FAIL; original повторно проверен и не изменён. Semantic consistency проверяется независимо от checksum. Partial capture не считается legacy; missing/contradictory environment data не заполняется guessed values.

Interrupt `tmp/t15-environment-interrupt-20261014`: PASS167.309s, partial receipt210clients/48payload hashes/cleanup verified. Before/after environment binding и raw projection согласованы, after capture доступен при parent cancellation. Environment unknown по explicit unavailable fields, app unknown10probes/4unavailable/2skips; execution FAIL(aborted), integrity PASS. Никакой interrupted run не превращён в valid scientific data.

После review fixes normal `tmp/t15-environment-normal-v2-20261015`: PASS186.067s, 385clients/49payload hashes/cleanup verified; новая production captured-command boundary выполнена. Independent environment/app/raw audit согласован, environment unknown по тем же7 fields. Generator390planned/385actual/5drops/gap0 правильно FAIL, остальные functional gates PASS; такой run остаётся quality-invalid, не заменяет первую корректную arrival fixture и не служит scientific result.

## Checks и remaining acceptance

Valid engine decode сначала воспроизведён RED на stub, затем GREEN. Негативные Go cases: daemon/version/platform/resources, bool/duplicate/extra/oversized/non-UTF8/Compose bounds; post-capture daemon change, cancellation и bounded failure prefix. Native host test допускает unavailable только с reason. Python negative fixtures проверяют raw projection/types/reasons, binding/phase/UTC/ownership, before/after host/engine changes и partial capture; pair auditor сохраняет false global flags.

Fresh whole-boundary review нашёл2P2, оба воспроизведены RED→GREEN: forged non-null host virtualization/power/isolation проходили offline audit; generic command executor отбрасывал malformed/failed stdout. Auditor теперь требует null+not_observed для ненаблюдавшихся host facts. Environment-only captured executor сохраняет bounded raw при malformed UTF-8/nonzero exit; existing strict command semantics неизменны. Native helper child проверяет failed stdout и strict discard, command whitelist отвергает full dumps/exec до invoke. Oversized invalid output остаётся prefix limit+1 с failure marker.

Windows full Go tests/vet/build, Linux full race/external consumer PASS; после guard changes affected Environment/OwnedDocker/ComposeOwner race PASS. Python134tests PASS. Format/diff check changed files PASS. CI предыдущего sampler afea0a37/38598739199 all3SUCCESS. Hosted CI нового milestone фиксируется отдельно после push.

Следующие обязательные части T15: generator/auxiliary resource observations, runtime/resource coverage/eligibility verifier, canonical manifest/seal, native/batch integration и immutable per-attempt index. Native CPU/RAM/kernel observations не доказывают quota/cpuset enforcement всех контейнеров, absence of contention или измерительную точность. T15 остаётся In Progress.

## Повторная offline проверка

Из активированной Python environment проекта: `python -m tests.compose_run_check --input <owned-run-dir> --mode normal --verify-daemon` (для interrupted fixture mode interrupt). General report: `python -m scripts.verify_run --input <owned-run-dir>`; наличие generator fail сохраняет nonzero exit, а environment unknown не превращается в pass. Raw каталоги остаются ignored/private. Для чистого checkout actual fixture запускается существующим `TestRunComposeLive` с pinned app image и новым ARR_COMPOSE_RUN_FIXTURE_DIR; нельзя переиспользовать каталог выполненного run.
