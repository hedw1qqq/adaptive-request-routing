# ADR 0011 — control ACK и измеренные интервалы событий

10.10.2026. Принято для runtime T14 по scoped senior-architect plan. Это control executor, а не полный runner/clock certification.

## Семантика и границы

`internal/experiment.Controller` владеет run_id, уникальными admin origins и журналом `(target,event_id)`; actor interfaces отделены от policy/data plane. Initialize применяет полный initial_states и подтверждает все ACK до разрешения warmup. RunEvents ждёт offsets относительно переданного **фактического** measurement TimeAnchor и одновременно отправляет targets одного события. Ошибка сохраняет все records; caller не начинает generator при ошибке initialize. При отмене оставшиеся commands фиксируются как failed/not attempted. Никаких retries/redirects/proxy, одна отправка control command; повторный target/event_id локально отвергается. Fresh processes и sole control ownership обязательны: серверный replay сам по себе не доказывает новое применение.

TimeAnchor содержит host origin time (runtime сохраняет monotonic Go component) и nullable uncertainty. UTC timestamps — diagnostic/correlation, bounds — Go monotonic elapsed. Новый timeline явно сохраняет phase (`initialization|measurement`), action (`state|stop|start`), origin_utc, attempted, nullable sent/ack, planned offset, nullable actual lower/upper, anchor uncertainty, reported server applied UTC/boot offset и nullable failure_reason. Initialization offsets относительны собственному origin, не measurement t0; их нельзя смешивать в анализе. Ранее timeline writer отсутствовал, schema v1 уточняется до первого real output; HTTP/admin/public routing v1 не меняются.

Для successful state ACK host send/read-complete interval ограничивает применение fresh event; exact run/event/state match обязателен. Reported server time не считается синхронизированным host clock. При timeout/invalid ACK реальное применение может быть неизвестно: actual bounds null, даже если endpoint мог успеть изменить состояние. Not attempted имеет sent/ack/bounds null. Anchor uncertainty хранится отдельно; суммарная uncertainty не равна одному RTT. Unknown uncertainty запрещает H1 timing claim; T16/runtime отдельно проверяют producer/host clock binding и ≤10ms с boundary sensitivity. Controller не выдаёт eligibility=true.

State transport: owned http.Transport, proxy/redirect/retry отключены, bounded8KiB response, explicit timeout, schema+exact JSON validation, MIME application/json, exact payload echo, valid UTC and nonnegative replica boot offset. Admin origins distinct HTTP origins без credentials; mapping target→owned Compose service проверит runtime, admin v1 не содержит replica_id echo.

Stop/Start идут через ProcessControl interface: успех должен означать проверенный owned process state. Start не означает readiness/health recovery. Конкретный Docker adapter и resource ownership — следующий этап; fake ProcessControl только test seam, не evidence настоящего stop/start.

## Реализация и state changes

Согласованный internal API: NewController(runID, targets, options), Initialize(ctx, Config), RunEvents(ctx, TimeAnchor), Close(). Initialize копирует весь валидированный config; RunEvents не принимает новый config. Wall-only или future anchor отвергается до reservation; нужно host time.Now()/Add с сохранённым monotonic component. Close отменяет waits/IO; owner join активный вызов перед освобождением callback/adapter. ProcessControl обязан соблюдать context и не возвращать непроверенный process state; nil после deadline отклоняется. Record=nil возвращает rows caller без сохранения файла: это не готовый raw writer/seal.

- Typed TimelineEvent/TimeAnchor, bounded Controller ledger≤4096commands, parallel target execution, deterministic returned order. Locks только вокруг reservation; IO/record callbacks вне lock. Returned records сохраняются даже при sink failure; runner помечает run invalid, а не теряет ошибку.
- Additive schema references/strict checks в Go/Python для timeline и admin-response; sent nullable только при attempted=false, applied требует ACK/bounds, failed bounds null. Recorder получает отдельную копию.
- Tests сначала: actual httptest replica admin initial/degrade/recover, request count/no redirect/retry, malformed/missing/duplicate/mismatched ACK, timeout/unknown application, cancellation before dispatch, parallel multi-target coverage, recorder failure/duplicate ledger, fake process events и clocks.
- Затем общий test/vet/build/race, schema fixtures и CI, обновление T14 evidence/Issue. Next runtime интегрирует actual k6 anchor, owned Docker ProcessControl, bounded collection и interruption/repeats. Full T14/precision gates остаются открыты.
