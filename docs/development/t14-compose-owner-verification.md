# T14 — generated deployment и базовый Compose owner

12.10.2026. [ADR0021](../adr/0021-owned-compose-execution.md), [общий план](../architecture/compose-execution-plan.md). Реализована первая граница создания/владения, общий RunCompose/CLI ещё не реализован.

BuildComposeDeployment — pure builder JSON-spec: exact config CLI, image pins, явные UID/GID/CPU sets/memory, N replicas + router/generator/relay/Prometheus/Grafana, data/internal-clock/relay-only-control networks и loopback publications. Все научные настройки остаются в saved config. Read-only input mount отдельный от root0700/staging; token только placeholder в spec. Paths с interpolation и неподдерживаемый scrape interval rejected до IO.

NewComposeOwner принимает ctx deadline/явный context/record callback и существующие exact generated spec/config files. Fingerprint daemon, пустой project/net namespace и image IDs проверяются до Create. Create сохраняет intent перед единственным real Compose dispatch, discover проверяет full IDs/labels/roles/images/restart/network identity. Start запрещает generator; readiness/Initial ACK/start producer принадлежат будущему coordinator. Cleanup принимает independent bounded ctx, проверяет identity перед stop/remove, удаляет только свой inventory и проверяет отсутствие containers/networks. Partial deletion отражается в active ledger; canceled/overflow dispatch никогда не подтверждает total cleanup по одному текущему empty snapshot. Atomic busy guard возвращает typed error, без ожидания network IO под mutex; callback reentry не deadlock.

## Фактические проверки

- Pure projection/topology/params/pins/paths/ports/CPU-set/ranges/UID negatives; actual installed Compose2.38.2 принимает generated9service/3network spec без создания ресурсов.
- Fake daemon/Compose: full create/start/cleanup, immutable callback maps и reentry, duplicate dispatch, generator sole-start restriction, foreign object/daemon change без cleanup mutation, partial create, uncertain cancellation, callback failure до dispatch, concurrent busy rejection. Linux focused race прошёл; Windows Go tests/vet/build прошли.
- Actual Docker: `tmp/compose-owner-bounded-20261012`,9created services/3networks,8started services, generator fresh created. Тест100.20s включая cleanup. Independent Python audit + fresh daemon inventory подтвердили absence. Source image локально собран из dirty worktree, scientific source/resource/H1/H2 flags=false.

Два failed runs сохранены отдельно. `tmp/compose-owner-20261012`: platform-specific image inspection ошибочно сопоставлялась с Container.Image; Docker хранит input/index ID, child platform ID отличен. Проверка исправлена на обычный image inspect; idle9containers/3networks удалены после отдельной проверки full IDs/labels/image/daemon, recovery receipt сохранён. `tmp/compose-owner-final-20261012`: creation/start прошли,45s cleanup budget истёк после удаления8containers; оставшийся exited router и3empty networks отдельно проверены/удалены. Success этим failed runs не приписан. Cleanup fixture budget увеличен до2min; independent from parent. Ни работающий процесс, ни невидимый ресурс не объявлялись исчезнувшими по одному timeout.

CI добавляет actual spec/owner/Python stage; hosted result проверять по exact commit, не по YAML. Generator workload и производительность в этой fixture не измеряются.

## Дальнейшая граница

Physical limits/actual port/network membership/mounts/runtime startup diagnostics и readiness ещё должны проверяться coordinator до arrivals. Current creation_verified означает identity/create completion; не resource_verified, не readiness и не scientific seal. Source build provenance, generator/forwarder/ACK/barrier/process faults/retained raw/measurement completeness, interruptions/repeats и T15 остаются открыты. Общий scope не сокращается до creator-only или state-only; T14 In Progress.
