# T14 — actual producer origin и conditional clock binding

10.10.2026. [ADR0013](../adr/0013-producer-clock-binding.md). Реализован следующий internal runtime component; scientific runner и precision certification ещё не готовы.

## Проверяемая цепочка

Native pinned k6 v2.3.0 выполняет три probes в setup в настоящий Go httptest handler, затем в iteration0 сохраняет source scenario.startTime/Date.now/probes в ARR_ANCHOR до data attempt. DecodeProducerAnchor/Bind сверяют schema/run/IDs/echo/monotonic ownership, сохраняют host offsets и строят пересечение conditional causal intervals. Warmup добавляется к estimated origin; Controller получает host monotonic TimeAnchor только после phase barrier. Replay отвергается, ledger максимум3, response/body input bounded4KiB. Constructor не открывает порты: runtime owner ещё должен ограничить listener/network/timeouts и ingest stdout.

Native fixture имеет три режима: bound protocol успешен, passive marker сохраняется без возможности Bind, HTTP409 probe приводит к ошибке setup и нулю work attempts/anchor/events. В успешном режиме один marker, work arrivals/server requests/terminal/summary counters совпадают. Никакие данные не являются pilot/confirmatory или absolute-clock calibration. Специально сохраняются clock_error_bound_ns=null и h1_eligible/h2_eligible=false, TimeAnchor.Uncertainty=nil независимо от conditional width.

## Checks и границы evidence

- Tests добавлены до implementation: Go undefined-symbol RED, затем focused suite GREEN; JS missing-export RED, затем161assertions в закреплённом k6 GREEN.
- Windows all-Go test/vet/build и Linux WSL full race прошли; race включал opt-in native producer test. Focused tests3повтора: strict identity/schema/null/duplicate/case/UTF8/size, request/ACK replay, clock span/backwards/step inconsistency, wall-only/future launch/receipt, unsafe phase offsets, concurrent probe/binding single reservation и immutable output.
- Python21unittest и4Go-emitted JSON records (synthetic+native anchor/binding) прошли. Python независимо пересчитывает conditional bounds по host/source probes, отвергает mismatches и любые попытки заполнить bound/H1/H2=true.
- Девять generator scenarios (success/invalid/queue/redirect/reset/contradictory/deadline/drops/backpressure) прошли в native Linux k6. Сохранённые224client events,9plans/summaries/actual passive anchors отдельно strict validated pinned Windows Python. WSL system jsonschema устарел, поэтому использован existing --skip-schema-validation только на функциональном запуске; проверка сохранённых records выполнена отдельно. CI использует pinned Python и проверяет схемы в том же запуске.
- Hosted [CI38085836683](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38085836683) для bc9140e завершился SUCCESS во всех3jobs. Native clock test/Go→Python contracts, прежние generator/job fixtures и real Compose checks проходят. Это protocol/functional evidence, не точность часов.

Незакрыто: Docker producer→private host listener, runtime streaming/phase barriers, clock drift/steps over whole run и ≤10ms H1 bound, H2 native accuracy, raw boot/O08 active-kill completeness, resource validity, run/collect/repeats/interrupt, T15 seal. T14 остаётся In Progress.
