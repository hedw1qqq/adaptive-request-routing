# Container clock relay implementation plan

> Исполнение последовательно в текущем goal по executing-plans; main разрешён objective. После всех шагов требуется review всей границы. Каждый шаг имеет RED→GREEN/checks; T14 остаётся открытой до полного runner acceptance.

**Goal:** связать фактические container setup probes с host ProducerClock без публичного host listener и без новых scientific accuracy claims.

**Architecture:** ephemeral private relay передаёт bounded POST через loopback control pull/ACK в host process. Только существующий ProducerClock генерирует host samples/ACK; source/ledger match и Bind неизменны.

**Tech Stack:** Go net/http/context, существующий Docker producer/pinned k6; новых зависимостей нет.

**Spec:** [ADR0019](../adr/0019-container-clock-relay.md).

## Global constraints / review focus

Ruling11.10: actual Docker internal-only helper не получил published host port. Relay дополнительно присоединяется к отдельному owned control bridge; generator остаётся на internal clock network. Конфигурация сети проверяется до Start; actual attached membership проверяется до Bind. Failed raw сохраняется в tmp/docker-clock-20261011, corrected fixture — tmp/docker-clock-bridge-20261011.

Schema1/protocol2, input<=4KiB,64hex ephemeral token, parent deadline,3ordered one-use probes,1pending offer/control pull. Host-only control origin — numeric loopback HTTP без proxy/redirect. No credential logging, IO under mutex, probe retry или guessed-clock fallback. HTTP owner задаёт bounded body/write timeouts и joins listeners. Scientific flags false/uncertainty null независимо от ширины интервала.

Проверить lost ACK после принятия relay, request cancellation в каждом направлении, Close/handler join и WaitGroup admission race, выдачу stale offer, wrong route/type/null/case/oversize/token и обход isolation через redirect/foreign origin. Реальный Docker ownership/network gate отличается от pure HTTP test.

## Шаг 1 — bounded relay

Files: internal/experiment/clock_relay.go и clock_relay_test.go. API NewClockRelay(ctx context.Context, runID, token string)(*ClockRelay,error), ProbeHandler()/ControlHandler() http.Handler, Close() error. ErrClockRelay typed sentinel. Exact probe/ACK DTO shared только с forwarder. Constructor проверяет deadline/run/token; requests — auth/path/method/content/body до reservation. Mutex защищает ledger/pending; buffered offer/ack channels<=1, никакого network IO в lock.

- [x] RED TestClockRelayRejectsInvalidConfiguration/StrictBoundary, one-use/order/auth/duplicate/expired ACK, concurrent pull, Close/parent-cancel joining. Run `go test ./internal/experiment -run ClockRelay -count=1` → missing API.
- [x] Implement state/handlers, повтор команды → GREEN. Failed outstanding exchange прекращает session; idle canceled pull сам по себе не расходует probe.
- [x] Focused Linux race и исходный ProducerClock tests.

## Шаг 2 — host forwarder и настоящая HTTP причинная цепочка

Files: internal/experiment/clock_forwarder.go и clock_relay_test.go. API RunClockForwarder(ctx context.Context, origin, runID, token string, clock *ProducerClock) error. Только loopback origin, proxy=nil, redirects rejected,1s HTTP timeout/4KiB body;250ms204 polls допустимы, network failure не повторяется. Host Clock принимает exact original bytes, ACK response повторно проверяется перед POST relay.

- [x] RED TestClockRelayHTTPBinding, false origin/token/run/order/response/redirect cases; фактический producer HTTP client получает3ACK, затем Bind сверяет ledger/anchor и scientific flagsfalse. Никакой fake clock precision.
- [x] Implement, GREEN; source canceled/Close/expired ACK не становятся successful forwarder. Ledger samples сохраняются в Binding для offline audit.
- [x] Полные Go/race/vet/build, source-independent expectation checks; evidence документация отдельно помечает HTTP boundary.

## Шаг 3 — CLI/private Docker integration

Files: cmd/clock-relay/main.go и tests, Dockerfile; load/core.mjs/workload.mjs/selftest.mjs; owned Docker live fixtures/CI/Python checker. CLI принимает listeners/run/deadline и token через env; два handlers раздельны, HTTP read/header/write timeouts, SIGINT/SIGTERM joins. Docker creator проверяет helper image/labels/generation, two-member private clock network и exclusive host127.0.0.1 control publication. Build из pinned Go/runtime, no privileges/socket/host network.

- [x] RED CLI invalid config/secret handling/stop and JS token/header compatibility; реализовать и GREEN. Existing native mode без token остаётся совместим.
- [x] Actual pinned container k63probes→host forwarder→Clock.Bind; source/raw/counts/ledger independent Python recomputation. Setup failure предотвращает actual arrivals; HTTP/CLI cancellation joins; actual producer cancellation проверена отдельно ADR0018. Verified generator/helper exit и owned cleanup.
- [x] CI fixture добавлен; documentation/interfaces/status/handoff/tasks обновлены. Hosted verification по exact commit и Issue/Project sync фиксируются после push. Не закрывать T14; дальше общий Compose creator/run/collect/resources/repeats/O08/T15.
