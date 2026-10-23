# ADR0054 — monotonic mode существующего private clock relay

Принято23.10.2026, scoped plan по senior-architect после ADR0052/0053. Public routing/HTTP work/исследовательские контрасты не меняются. Цель — использовать actual SDK source в Docker с прежним owned host clock, без timestamp conversion и нового сервиса.

## Выбор

`NewMonotonicClockRelay(ctx, run, token)` выбирает явный ns mode того же ClockRelay. Default NewClockRelay и его пяти-/шестиполевые probe/ACK остаются прежними. Mono probe listener принимает только `/clock/v1/monotonic-probe` и exact schema ADR0052; control pull/ACK routes, auth64hex, bounded body, один pending offer/pull, три одноразовых p0–p2, timeout/cancel/join и исходные bytes сохраняются. Mode не определяется по входящему запросу. Epoch и nondecreasing sent_source_ns закрепляются на сессию; malformed/foreign/mixed source не допускается.

Mono ACK проверяется отдельной schema и против original run/probe/epoch/sent ns, затем исходные bytes доставляются producer. Shared exchange state machine не создаёт timestamp. Ready response mono mode дополнительно содержит clock_source=`k6_go_monotonic_spike_v1`; legacy response остаётся ровно прежней формы. Ready не доказывает ownership/accuracy, новые creator/readers должны выбирать ожидаемый mode явно.

RunClockForwarder выбирает формат/path по explicit constructor mode переданного ProducerClock, проверяет исходный probe и ответ host handler и передаёт raw без reserialization. Source mismatch/ACK failure терминальны, без retry/fallback; empty polls остаются bounded250ms. Новый `clock-relay --clock-source k6_go_monotonic_spike_v1` выбирает ns constructor, default `legacy`; unknown mode rejected до listeners. Token не выводится.

## Затронутые области и проверка

Изменяются clock_relay/clock_forwarder, bounded protocol helpers, CLI и focused tests. Reuse producer-monotonic-probe/ack schemas и уже проверенный host ledger/SDK, не создавать второй relay/forwarder. Native/legacy behavior сохраняется.

Проверки: auth/path/body/schema/extra/null/unsafe/order/replay/epoch/ACK mismatch; raw byte identity включая форматирование; mixed modes, pending cancellation/Close/concurrency; actual HTTP host→relay round trip и Go/Python conditional binding. Затем actual pinned SDK в owned Docker с отдельными private/control networks и read-only SDK executable: successful setup+data stream и interrupted/failed setup, exact container/network ownership cleanup. Synthetic/unreachable work endpoint не выдавать за проверку производительности реальных реплик.

Основной RunCompose/CLI/batch/provenance/runtime/canonical pipeline пока не получает mono mode автоматически: его интеграция и actual full owned run — следующие обязательные шаги. Clock_error_bound=null/H1/H2=false; relay расширяет conditional causal interval, не устанавливает absolute clock rate/drift bound. C_ref/headroom/precision/pilot/science gates этим ADR не закрываются, main series отдельно.

Для actual SDK fixture существующий DockerProducer получает explicit `ClockSource` (пустой=legacy либо `k6_go_monotonic_spike_v1`), отдельный typed await/stream и строгую пару `/arr-k6` + bound workload args. Image/daemon/generation/labels/logging/cleanup проверки прежние. Creation/source/config/mount provenance по-прежнему принадлежат creator и отдельным T15 readers; source не выводится из pinned base image, mode не означает attestation. Fixture проверяет host SDK reference до/после и монтирует executable read-only; основной creator/RunCompose ещё должен реализовать это согласованно. Legacy snapshot/receipt wire не расширять молча.
