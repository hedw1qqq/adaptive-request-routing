# Задачи реализации и исследования

**30.11.2026:** актуальная постановка — [ADR0069](../adr/0069-http-router-study-revision.md), программа — [P2-HTTP-1 revision2](../experiments/http-router-amendment-v2.md), работы — [W1–W7](../architecture/http-router-study-plan.md). G1 и обязательная независимая проверка DAE разделены; проект12 diagnostic +62 main runs. Ниже сохранена историческая декомпозиция protocol2, не новая обязательная очередь468/738. T-ID сохраняются; документационная ревизия не закрывает Issues или scientific gates. Фактическая готовность — PROJECT_STATUS.

30.10 после ADR0066: [accounting collection/analysis verification](t16-accounting-collection-verification.md). Full/lean raw family/paired plan/reader/V08 functional path готов;482full Python/3skips до axis fix,21final focused/9Linux PASS. Actual12one-cycle processes, normal CLI/render/final PNG/storage PASS, performance samples0. Следующая работа T16/T17 — fast HTTP observer on/off fixture/collector и remaining qualification/eligibility/reproduction; новый accounting smoke не нужен. T16/T17 остаются In Progress.

30.10 E10/T16/T17: [test-only lean harness и проверки](t16-lean-accounting-verification.md) по ADR0065 готовы; production API не менялся. Full Go/race/vet/build/consumer и35Python focused PASS. Приёмка lean требует ещё собственного bounded collection/parser/reader и реальных samples; G3 parser accounting rows отвергает. V08 lean пока unavailable, T16/T17 открыты. Следующий шаг — этот collection adapter, затем fast HTTP и remaining eligibility/reproduction; новых measurement readiness нет.

Protocol 2 и public API v1 по ADR0001/ADR0002. Ниже канонические спецификации задач; текущие статусы и evidence находятся в PROJECT_STATUS.md и GitHub Issues. Инженерная реализация авторизована 09.10.2026. Ссылки задач находятся в [github-tracking.md](github-tracking.md).

T15/T16 checkpoint24.10: PR35 merged04aa9ae, exact71e5e3b CI40089778395 all3SUCCESS; [SDK batch evidence](t16-sdk-batch-verification.md). [6monotonic replica1 repeats](t16-monotonic-replica-calibration.md):66 600closed/D0, independent audits/cleanup и plots verified;365pass3/3,375latency fail3/3. C_ref=null: следующая работа replica-2–4/aggregate direct profile, final resource/headroom/warmup и matched pilot. Source scaffolding не повторять; native Linux runner placement обязателен на текущем ПК. T15/T16/T17 не закрывать; native H2 precision и independent backup не выполнены. Старые dated checkpoints ниже — история, не повторная очередь работ.

P0 — блокирует достоверный результат; P1 — обязательная завершающая/расширенная часть. Сложность S≈0.5–1, M≈1–3, L≈3–6 рабочих дней автора с проверкой; это плановая оценка, не обещание скорости ИИ. Машинное время экспериментов учитывается отдельно.

## T01 — Согласовать scope, оборудование и правила ВКР

- **Описание:** подтвердить stateless-смысл реплик, экспериментальный вклад, доступный Linux/WSL2 host, календарь и требования кафедры.
- **Цель:** устранить внешние ограничения до реализации.
- **Предусловия:** прочитаны research и technical-specification; доступен автор ВКР.
- **Зависимости:** нет.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** запись решений O01/O02 и hardware inventory в docs; вопросы без ответа явно остаются открытыми.
- **Приёмка:** scope после ADR0001 принят в технической части; host/resources подтверждены; требования университета подтверждены либо явно неизвестны, без фиктивного согласования.
- **Проверка:** review автора, inventory среды, чтение public-api и protocol2; список O01–O07 с ответственными.

## T02 — Закрепить схемы v1 и версии инструментов

- **Описание:** закрепить совместимые версии инструментов; описать schema_version1/protocol_version2, algorithm+variant, два клиентских интервала, precision evidence и public API types.
- **Цель:** сделать контракты проверяемыми до сервисов.
- **Предусловия:** известен целевой OS/architecture.
- **Зависимости:** T01.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** schemas, version lock, примеры валидных и ошибочных документов, документация units.
- **Приёмка:** unknown fields/ranges/несовместимые variant отклоняются; defaults явны; версии не latest; все public outcomes/errors, raw native/full-call поля и matrix IDs отражены.
- **Проверка:** schema fixtures и review соответствия Markdown.

## T03 — Создать Go-каркас и базовую CI

- **Описание:** создать Go module, публичный routing package, CLI router/replica/experiment и pinned build environments.
- **Цель:** единый путь сборки и проверки будущего кода.
- **Предусловия:** T02 contracts готовы; код ещё не считается работающим стендом.
- **Зависимости:** T02.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** module, public API surface v1, CI format/vet/unit, отдельный consumer module; без утверждения готовности policies.
- **Приёмка:** clean clone собирается; внешний consumer импортирует routing без internal; CI не выполняет научные performance claims на shared runner.
- **Проверка:** локальный Linux build и CI run; опубликованные команды действительно выполнены.

## T04 — Реализовать управляемую реплику

- **Описание:** workers/FIFO, delay и CPU workloads, deterministic work_index mapping, cancel, overflow, admin v1, readiness.
- **Цель:** воспроизводимая конечная обслуживающая мощность.
- **Предусловия:** schemas и Go-каркас доступны.
- **Зависимости:** T02, T03.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** replica binary/module, admin state machine, queue/service events, fixtures.
- **Приёмка:** c slots/Q queue соблюдаются; queued cancel удаляет работу; service multiplier захватывается при старте; нет неконтролируемых горутин; CPU выполняет фиксированный объём.
- **Проверка:** FIFO/overflow/cancel/idempotency tests, race; ручная сверка малой известной очереди.

## T05 — Реализовать HTTP dataplane маршрутизатора

- **Описание:** validation, deadlines, shared transport, ровно одна попытка, нормализация upstream/client failures.
- **Цель:** общий неизменный транспорт для всех policies.
- **Предусловия:** replica API доступен, временный fixed-target diagnostic path допустим.
- **Зависимости:** T03, T04, T06.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** HTTP adapter над публичным Balancer, mapping ReplicaID→URL/Outcome, cancellation, one-attempt, bounded body.
- **Приёмка:** success/502/503/504 различимы; physical retry исключён; любой successful Pick получает ровно один Complete, включая not_sent; network I/O вне library lock.
- **Проверка:** fake upstream integration tests, disconnect/read-error cases и подсчёт реально принятых запросов.

## T06 — Реализовать публичную библиотеку и reservation/accounting

- **Описание:** public New/Pick/Complete/SetAvailable/Snapshot/Close, instance-owned leases, epochs, pending list и admission по public-api.
- **Цель:** убрать concurrency-искажения сравнения.
- **Предусловия:** T03 module и публичные типы доступны; HTTP не требуется для contract tests.
- **Зависимости:** T03.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** routing Balancer, typed errors/receipts, lifecycle state, тесты внешнего consumer и race.
- **Приёмка:** cap4096, n≥0, O(1) remove; duplicate/foreign не мутируют и не panic; invalid Outcome не потребляет lease; ErrClock на Complete освобождает без обучения; Close timeout сохраняет обязательства; Snapshot не обучает.
- **Проверка:** external-module lifecycle, concurrent Complete, invalid/foreign/old-epoch, fake clock, Close/drain; global registry completed tokens не растёт.

## T07 — Реализовать общий health manager

- **Описание:** UP/DOWN, independent active/passive streaks, cooldown, epochs, reset estimator hooks.
- **Цель:** одинаковая обработка недоступности всех алгоритмов.
- **Предусловия:** accounting умеет epochs, replica readiness реализован.
- **Зависимости:** T04, T06.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** probes и state transitions, no_healthy rejection, health events.
- **Приёмка:** 3 failures/2 recovery probes и cooldown2s; queue_full не eject; Peak reset zero/cold, A05/A07 r0; old probe/completion epoch не влияет; outcomes/probes сериализованы общим health adapter.
- **Проверка:** fake clock timelines, all-down, restart, late completion/probe и short Complete→SetAvailable interleaving; конфигурация одинакова для методов.

## T08 — Реализовать Round Robin и Random

- **Описание:** политики A01/A02 и policy registry без индивидуального транспорта.
- **Цель:** простые контрольные алгоритмы и первый MVP.
- **Предусловия:** общий lifecycle и health готовы.
- **Зависимости:** T06, T07.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** policy implementations, IDs/config validation, unit tests.
- **Приёмка:** RR при неизменном H даёт счётчики с разностью≤1; Random воспроизводит draws при фиксированном порядке; DOWN никогда не выбирается.
- **Проверка:** точные sequences, m=0/1, membership changes; statistical distribution check с фиксированным seed без flaky p-value gate.

## T09 — Реализовать LIF и P2C-LIF

- **Описание:** full-scan minimum с равномерными ties и выбор двух разных кандидатов.
- **Цель:** получить сильные queue-aware baselines.
- **Предусловия:** n_i и policy registry корректны.
- **Зависимости:** T08.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** A03/A04 и тесты minimum/ties/sampling.
- **Приёмка:** LIF выбирает минимум; P2C при N=2 сравнивает оба; выбор и reservation неделимы; full scan не внедрён в P2C hot path.
- **Проверка:** enumerated states и concurrent selections, microbench shape без performance claims.

## T10 — Реализовать EWMA и Peak baselines

- **Описание:** A05 и source-pinned scalar Peak metric A06; адаптации HTTP/penalties/health/ε явно отделены от Finagle.
- **Цель:** честное сравнение с latency-aware методами.
- **Предусловия:** fake monotonic clock и accounting доступны.
- **Зависимости:** T09.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** estimators, config validation, score snapshots, formula tests.
- **Приёмка:** Peak observe(0) только при решающем чтении; no floor10ms; zero/cold penalty, immediate peak/reset совпадают с формулами; Snapshot и trace не изменяют state; pinned source указан.
- **Проверка:** трассы холодного idle/occupied, idle decay, чтение→completion, outlier, одинаковые timestamps, m1/ε branch, old epochs; fixtures из algorithms и оба Finagle source files.

## T11 — Реализовать DAE и его абляции

- **Описание:** DAE/default,no_age,single,no_explore и Peak/with_age как дополнительные variants.
- **Цель:** реализовать исследуемую модификацию без лишних источников информации.
- **Предусловия:** baselines A05/A06 проверены.
- **Зависимости:** T10.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** DAE, ablation profiles, negative examples.
- **Приёмка:** DAE/no_age имеют идентичные τ/prior/floor/ε/health/transport, различается только β; нет независимого tuning; long-job/free-worker и completion-order контрпримеры зафиксированы.
- **Проверка:** config diff whitelist только β и variant; synthetic trace при β0, τequal, до первого completion, stale recovery; механизм без oracle.

## T12 — Реализовать наблюдаемость

- **Описание:** metrics, async events, resource counters и Grafana panels по metrics.md.
- **Цель:** видеть влияние policy и причину отклонения.
- **Предусловия:** router/replica lifecycle стабилен.
- **Зависимости:** T06, T07.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** metrics, bounded async events, age_active/age_changes_winner и первые timestamps, 1% pair traces с отдельным observation RNG; dashboard.
- **Приёмка:** request_id не label; losses counted; Snapshot не вызывает Peak Get; diagnostics не потребляет policy RNG; no_age hypothetical β=.5 не влияет на выбор.
- **Проверка:** known-count, deterministic trace, logging off/on, buffer overflow и decision-trace equivalence.

## T13 — Реализовать генератор и два клиентских измерителя

- **Описание:** k6 arrivals, unique work_index, full-call Date.now и native Response.timings.duration в одной записи, timing evidence.
- **Цель:** отделить внешнюю λ от скорости ответов.
- **Предусловия:** закреплена версия k6 и HTTP contract.
- **Зависимости:** T02, T05.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** load scenarios, JSON terminal events через stdout/runner, index/seed validation и plan generator; clock source/resolution в manifest.
- **Приёмка:** одна iteration→одна attempt; full-call для SLO, native без DNS/connect для H2; float ms не округляются до integer ms; null/missing native у success не скрывается; clock sources и conversion tested; допустимые HTTP status↔error_code по interfaces, несовпадения/unknown дают invalid_response.
- **Проверка:** source review закреплённого k6, unit conversion/clock fixtures, fast endpoint rate/drop/backpressure, классы неизменны между policies; precision report для T16.

## T14 — Реализовать runner и fault timeline

- **Owned deployment prerequisite (ADR0021):** actual generated Compose create/base owner проверены с9services/3networks и independent cleanup audit; [evidence](t14-compose-owner-verification.md). Для общей приёмки ещё нужны actual resource/ports/mount/network membership и readiness, coordinator/collector/process faults/interruption/repeats. CreationVerified не scientific eligibility; повтор canceled dispatch запрещён и uncertain cleanup остаётся unverified.

- **Service configuration prerequisite (ADR0020):** creator передаёт exact config в router/replica `--config`, сравнивает startup projection/hash/actual GOMAXPROCS; scientific overrides запрещены. Controller применяет initial states с ACK. Acceptance включает uint64/zeros/all variants, CLI fail-before-artifacts, diagnostic failure, actual compiled race services с независимым Python audit и >3s response при разрешающем deadline. [Evidence](t14-service-config-verification.md); эта граница выполнена, общий run/collect остаётся открыт.

- **Описание:** validate/plan/run/collect, Compose project isolation, warmup/barrier/events/drain/cleanup.
- **Цель:** автоматизировать воспроизводимую процедуру без ручного вмешательства.
- **Предусловия:** k6, admin API и контейнеры доступны.
- **Зависимости:** T04, T07, T12, T13.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** runner, S1–S7 и E10 plan, все variants в общем paired order; protocol/version, clock/timeline records. Actual k6 origin через setup probes/ARR_ANCHOR по ADR0013; conditional width и unknown accuracy сохраняются раздельно.
- **Приёмка:** план даёт468/738workload runs при n10/20 плюс отдельные E10/pilot/calibration/reproduction; reused comparators не дублируются. Budget/registered разделены, phases/n/seed/E09 и pilot hashes совпадают; validate/resolve/resolve-job сохраняют seeds/zeros/provenance; canonical jobs без tuning. Initial state ACK и recorder success обязательны до warmup. Actual origin относится к scenario.startTime, а не container launch/stdout receipt; probe identity/ordering/ownership проверены, host samples сохраняются. Unknown drift/error не превращается в precision gate по ширине conditional interval. RunProducerEvents требует Initialize ACK, пишет binding до barrier и возвращает not-attempted events при canceled/closed warmup; even empty timeline ждёт origin. Native producer требует deadline/neutral config/storage budget, сохраняет raw и принимает schema-valid source/client/summary с совпадающими run/order/counts; IO/parse failure отменяет owned child, Close joins child/listener, observation-only timeout не перезапускает процесс. Docker CLI через native adapter запрещён. DockerProducer по ADR0018 принимает только fresh created full owned generator, сохраняет created до sole Start и generation после него; retained logs/summary и independently inspected exit0 обязательны. Cancel joins reader и проверяет stop с independent deadline; daemon/generation mismatch запрещает mutation, uncertain dispatch требует cleanup inspection. Passive container anchor не scientific binding. ClockRelay/RunClockForwarder/CLI по ADR0019 выполняют3ordered one-use probes через host clock; strict UTF-8/auth/4KiB, bounded polls и joins, verified internal/control network membership/loopback publication. Owner мониторит source и forwarder; ошибки setup запрещают arrivals, accuracy остаётся unknown. Общий Compose creator ещё обязателен. Native coordinator выполняет pure validation до IO, boot/readiness/initial ACK до load; caller-owned endpoints только state, purpose=functional. Exclusive artifacts/byte budget/fsync/hash/partial receipt, joins до закрытия files; receipt не scientific seal, completion relation только diagnostic. Полная measurement-window validation/resource/provenance остаются prerequisites общего run/collect/T15 (ADR0017). Timeline разделяет initialization/measurement, confirmed/unknown/not attempted; targets одного события параллельны, повтор command запрещён, failed ACK не создаёт actual bounds. Owned stop/start и interruption/cleanup безопасны; Start readiness проверяется отдельно. Новые physical streams имеют boot identity/sequence и startup/drain markers по ADR0014; unknown tail не становится нулевой потерей или фиктивным terminal.
- **Проверка:** config/uint64/zeros,468/738jobs и matched DAE/no_age equality; Go CLI/Python/k6 job fixtures; real native API/compiled CLI с fresh router/replicas, stream/raw/count/hash equivalence, wrong target key aliases до artifacts, initial ACK failure и parent cancellation; E02/E03/E08/initial-state clocks; counts/budget/order/E09 provenance negatives. Controller: real admin apply/recovery, strict exact ACK echo, no retry/redirect, timeout/cancel/Close, immutable ownership, recorder failure, ledger limit, parallel targets; Go→Python timeline fixtures. OwnedDocker foreign/daemon/port/state negatives и real pre-traffic stop/start/readyz fixture; boot-before/after, readonly identity, sequence/foreign/duplicate/gap/missing-shutdown negatives; real native kill/client-router outcome/unknown tail и native k6 live phase barrier/persistence/cancel/source-replay tests; DockerProducer: raw/record/parse/budget/exit/uncertain-dispatch/failed-stop negatives, actual pinned Docker k6 complete/cancel и Python raw/state audit; relay strict UTF-8-before-reservation/ACK/order/concurrent-pull/cancel/Close negatives, actual Docker3probes+bad-token0arrivals и independent Python conditional interval audit; затем active-fault/barrier/collection checks, H1 uncertainty≤10ms включая anchor binding (unknown запрещает claim), two-invalid-attempt stop и новый run_id при repeat.

## T15 — Реализовать артефакты и архивирование

19.10 complete local restore audit: [evidence](t15-retention-verification.md),6closed batches, exact reports/inventories, unsealed canonical envelopes и source-bound replay restored raw проверены. Empty runs/ omission regression исправлен; missing observed payload FAIL. Python198 tests OK. Осталось private backup storage/научные prerequisites; T15 IP. Далее независимая реализация T17, не повторная работа над уже готовыми слоями.

19.10 source-bound compiler bridge готов по [ADR0037](../adr/0037-source-bound-compiler-audit.md), [actual evidence](t15-source-compiler-verification.md). Fresh compiler/index/seal, registered provenance отдельно от pilot validity, late guards и cached-output rejection проверены. Осталось complete retention/pipeline acceptance на актуальных outputs и выбор резервируемого приватного raw storage; далее T17/T18/T16. T15 In Progress. Следующие dated пункты — история слоёв.

19.10 pure bulk compiler API/CLI готов: [evidence](t15-bulk-compiler-verification.md), максимум738jobs/1476resolutions и exact Windows/Linux responses проверены. Source-bound bridge ещё требуется; plan_provenance UNKNOWN, T15 In Progress. Следующий шаг — committed source/locked compiler replay proof + fresh audit integration по [плану](../architecture/plan-provenance-plan.md).

18.10 referenced-file stage: [evidence](t15-registration-reference-verification.md), optional external E09 integrity отдельно от pilot/selection validity, compiler остаётся UNKNOWN. Следующая задача — source-bound compiler replay по [плану](../architecture/plan-provenance-plan.md), T15 In Progress.

18.10 ADR0035: exact prepared inputs и fresh batch→canonical projection готовы; [evidence](t15-prepared-inputs-verification.md). Следующая работа — independent compiler/registration provenance, без подмены unknown metadata hash pass. T15 In Progress. Последующие абзацы — история предыдущих слоёв.

18.10 batch stage ADR0034: general ledger audit/immutable attempt index/canonical assignment-plan-raw join готовы; [evidence](t15-batch-verification.md). Provenance/science не выводятся из observed/external callback. Review preservation P2 исправлен, Python173/Go/race PASS. Далее batch→canonical projector и plan/registration provenance integration; T15 In Progress.

Актуально18.10 после ADR0034: общий native verifier готов, fresh Linux race API/CLI/SIGINT + independent bounded Python audit проверены; [evidence](t15-native-verification.md). Native raw не даёт router/physical/source/runtime/precision proof. Следующая реализация — общий batch ledger verifier, canonical job join и immutable per-attempt index; T15 In Progress. Ниже хронология предыдущих слоёв.

Последний слой ADR0033: canonical materializer/private immutable envelope и storage-only verifier готовы; [actual unsealed/source-bound evidence](t15-canonical-seal-verification.md), Python153 PASS. Не считать synthetic storage-ready fixture научным seal. Далее native/batch identity+verification и per-attempt index; task In Progress. Ниже хронология предыдущих слоёв.

Актуально после ADR0032: multi-domain runtime/resources/coverage verifier и monotonic origin готовы, [evidence](t15-runtime-resource-verification.md). Missing machine/auxiliary facts и cadence gaps остаются UNKNOWN; verifier не сертифицирует этот shared host для main. Следующая реализация — canonical manifest/seal без guessed fields, native/batch integration и per-attempt index. Ниже история предыдущих слоёв; T15 In Progress.

**Текущее evidence:** bounded offline retention/actual normal+aborted round-trip готовы; [проверки](t15-retention-verification.md). General reconciliation, canonical manifest/provenance и immutable per-attempt index не завершены; Issue In Progress. Четыре reviewer P2 исправлены с негативными tests, gates не ослаблены.

Observed Compose per-run reconciliation реализован и проверен на actual completed/aborted artifacts; source/runtime/precision/completion gates unknown. Native/batch integration, canonical provenance/manifest и storage index остаются до полной приёмки.

Committed snapshot/local image build mapping реализован по ADR0024; actual binary metadata/hash mapping добавлен по ADR0025 и [evidence](t15-image-binary-verification.md). Owned run image binding ещё обязателен. Requested toolchain не является observed compiler proof; отдельный binary proof подтверждает GoVersion всех трёх ELF, не runtime или scientific eligibility.

ADR0026 step1 сохраняет actual container image_id и app execution arrays; [actual owned fixture](t15-owned-image-identity-verification.md). Для source pass ещё нужны immutable committed generator scripts, offline build/binary/run dependency verification и canonical manifest; старые runs не backfilled.

Step2 owned generator inputs реализован, [evidence](t15-generator-input-verification.md). ADR0027 добавляет committed runner capture, before/after executable observations и полный offline app+generator+runner binder; [commands/evidence](t15-source-binding-verification.md). Actual committed58389f1 compiled CLI/full-chain source PASS; corrupted runner copy rejected, original pass; generator drops отдельно quality-invalid. Runtime/resources по [плану](../architecture/runtime-evidence-plan.md), canonical manifest, native/batch/index ещё обязательны, Issue IP. Старые API fixtures без compiled runner proof остаются source unknown.

ADR0028 runtime reader/admin endpoint/schema и independent per-process audit реализованы; [actual v1 fixture/evidence](t15-runtime-observation-verification.md). ADR0029 добавляет owned app sampler, periodic resource samples, cancel/join и independent paired-stream audit; [evidence](t15-runtime-sampler-verification.md). Generator/auxiliary capture, coverage/runtime gate, canonical/native-batch/index ещё обязательны. Не объявлять T15 выполненной по app collection pass.

ADR0030 добавляет whitelisted engine/context/versions и native runner-host observations before/after, independent environment pair/raw auditor; [evidence](t15-environment-verification.md). Engine/runner domains раздельны; unknown power/virtualization/isolation не guessed. Далее generator/auxiliary resource capture и full coverage/runtime verifier, затем canonical/native-batch/index; Issue IP.

ADR0031 step1: owned local Engine stats client/decoder, actual fixture8records и independent raw/hash/ledger/image/counter audit готовы; [evidence](t15-engine-stats-verification.md). Следующая задача внутри T15 — step2 periodic generator/auxiliary collection/lifecycle, затем full runtime/resource coverage verifier; transport contract не закрывает T15. Optional response_id null+reason сохраняется, global flags false.

ADR0031 step2 periodic supplementary collection/lifecycle и paired offline engine auditor реализованы; actual normal/fault/interrupt и corruption checks в том же [evidence](t15-engine-stats-verification.md). Review2P2 start/completion races исправлены; Python143 и Go/race checks PASS. Следующий обязательный пункт — multi-domain runtime/resource interval coverage policy+verifier, затем canonical/native-batch/index. Stream consistency/functional fixture не закрывают T15.

- **Описание:** manifest/checksum seal, event validation/reconciliation и external storage index.
- **Цель:** исключить невосстановимые или неполные результаты.
- **Предусловия:** определено резервируемое приватное хранилище raw.
- **Зависимости:** T12, T14.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** artifact schemas/verification, immutable run index, retention procedure.
- **Приёмка:** все raw files имеют hashes; нет hash recursion; mismatch/loss/duplicates/unclosed physical boot invalid; active-kill eligibility требует отдельного O08 решения, missing tail=null; большие raw не попадают в Git; restore проверен. Canonical batch сохраняет exact prepared inputs до dispatch с учётом byte budget; projector использует fresh audit, known identity сохраняется при иных blockers, legacy unknown не заполняется. Compiler source/rebuild/full replay обязателен для plan provenance, зарегистрированные metadata/reference agreement отделены от качества пилота. Scientific eligibility дополнительно требует registration validity/runtime/precision и остальные gates.
- **Проверка:** повреждение тестового файла, missing events, round-trip archive/restore, secret scan; exact registration/template bytes и fractional values Go→Python; mutation raw/external plan во время staging запрещает publication; unsealed actual legacy и synthetic captured join.

## T16 — Откалибровать компоненты, точность и провести пилот

Latest28.10: [V08 microbenchmark reader/CLI/plots](t17-overhead-verification.md) реализованы поверх E10 collector:471full Python/3skips,10own Windows/9Linux non-renderer tests PASS, actual retained18process rows+2unavailable sections,2PNG/SVG/CSV/visual/storage PASS, raw unchanged/new loads0. Canonical filename sorting делает IDs одинаковыми Win/Linux. Full E10/T17 открыты: fast HTTP/lean coverage, complete eligibility/reproduction/source/resource/precision/H5 controls. Formal/pilot performance samples0/C_ref=null/backup=false. Процессы завершены; новые measurements только с fresh readiness. Ниже исторические checkpoints.

Исторический сбой28.10:110s group FAILED после первого HTTP attempt на256MiB manifest limit (raw295169654bytes), independent audits0/2unstarted/retries0. Cleanup/source15/tag restoration PASS, ПК освобождён. [Evidence и следующий byte-budget fix](../architecture/direct-calibration-warmup-plan.md#ограниченный-пилот-110s-остановка-по-бюджету-raw). Cached observed report не является успешной квалификацией; old raw не reseal. T16/AC09/AC10 не приняты, C_ref=null; следующая нагрузка требует нового freeze/плана/readiness.

Checkpoint28.10: PR43 merged4bf067c, exact222f24e CI40662657669 all3SUCCESS. [Staged110s support](../architecture/direct-calibration-warmup-plan.md#итог-дополнения-2810) и hosted3960/D0 independent replay PASS;429Python/Go suite/vet/focused race PASS. Новый local plan v2/source222f24e/3×1500rps/до45min подготовлен, но0started и свежей готовности ПК нет. Исходный90s warmupFAIL/C_ref=null/H2UNKNOWN сохраняются; это инженерный checkpoint, не приёмка T16/AC09/AC10.

28.10 [4repeat jobs](t16-equal-direct-repeats.md): all independent audits/cleanup/source15 PASS,603,000new requests/D0; с seed1001 по3raw-valid runs на1500/1550. Но predeclared auxiliary warmup1500/1002 FAIL25.8%p50spread>5%. Приёмка calibration не пройдена; сохранить failed diagnostic и всеpoints, не менять threshold/window задним числом. C_ref=null, новых loads без readiness нет. Далее проверка прогрева отдельным profile/pilot, individual sweeps/headroom/precision и matched pilot. Formal E10 samples0, backup=false; T16 IP.

28.10 independent engineering step: [E10 full-cycle harness](t16-e10-harness-verification.md), [plan](../architecture/e10-benchmark-plan.md).18G3/N/C cells, exact workers/public API/default clock, CPU/process и Pick wait раздельны. Linux/Windows focused, routing race/vet и одноцикловые smoke проверены; no HTTP/performance study, formal samples0. Приёмка слоя: joined workers на success/failure, exact op count/no leases, Windows CPU omission, valid metric units. Далее collector/V08/fast HTTP/lean reference; T16 IP. Fresh4-run aggregate repeat plan только подготовлен в Issue16, новая readiness ещё нужна.

Follow-up27.10: [staged warmup plan](../architecture/direct-calibration-warmup-plan.md) закрывает конкретный gap auxiliary single-stage helper после observed nonsteady1500rps. Engineering приёмка выполнена: legacy single-stage/100k cap сохранены; explicit connection input/zero-duration step/200k cap проверяются до creation; independent raw checker/hosted staged fixture+cleanup PASS; measurement offset=полный warmup, state не сбрасывается. [Две90+30s точки](t16-equal-direct-verification.md) completed/audited, auxiliary last-three-bin rule PASS; n1/rate не закрывает C_ref/AC09/AC10. Следом three-repeat/individual profiles/headroom/precision/matched pilot, новые loads только после новой readiness.

Checkpoint27.10: [три intermediate aggregate точки](t16-equal-direct-verification.md) audited, observed1500pass/1550fail gap3.33%, n1/rate; C_ref=null. PR38/ADR0062 закрывает created HostConfig bandwidth readback, full runtime gates отдельно. Следующая приёмка — three-repeat/individual+aggregate same-profile/warmup/headroom/precision и matched pilot; completed preliminary loads не повторять. ПК освобождён, новая measurement readiness обязательна.

24.10 [ADR0057](../adr/0057-bounded-api-inspection.md): periodic collectors API-only после bootstrap, shared endpoint/daemon/identity/generation checks, optional metadata compatibility. [Final actual evidence](t16-api-inspection-verification.md): stock389/D0,SDK390/D0,faults900/D0,aborted SIGINT;8roots audited; final skips0/0. Intermediate оставшийся CLI guard найден negative test и исправлен, raw сохранён. Не закрывать T16: C_ref/precision/calibration/pilot ещё отсутствуют. PR31 merged eff71aa; API collector ветка отдельно требует review/CI.

24.10 [ADR0056](../adr/0056-monotonic-offline-readers.md): new receipts поддержаны general verifier/retention/runtime/source/canonical. Actual7run reports, native archive/restore и2UNSEALED envelopes проверены; [evidence](t16-monotonic-runner-verification.md). SDK metadata не source proof, external executable ещё не упакован/не привязан к committed build. Следующая реализация — source/dependency proof и batch source registration; collector overhead независим. Calibration/headroom/precision/pilot пока не пройдены. T16 IP.

23.10 [ADR0055](../adr/0055-monotonic-runner-integration.md): общий native/Compose runner и CLI explicit SDK mode готовы; [actual replicated-service/raw/cleanup evidence](t16-monotonic-runner-verification.md). Native API/CLI89; Compose API325/CLI359 (drops65/31), SIGINT aborted103, faults855attempts/851physical/drops45 с UNKNOWN request reconciliation. Acceptance этого слоя: distinct receipt/source schemas, reference preflight+late guard,5captured imports, independent raw/config/seed/clock/hash/ownership audit и unchanged legacy regression. **Далее general verifier/retention/source/runtime/canonical readers и batch source registration**, затем actual нормативная calibration/headroom/precision/warmup/matched pilot. T16 In Progress; source/accuracy/science=false, C_ref=null. Ниже история, не повторная очередь реализации.

23.10 [ADR0054](../adr/0054-monotonic-clock-relay.md) — mono private relay/forwarder/CLI и explicit Docker source mode готовы. Actual SDK Docker300transport-error clients/3ns probes, badtoken0work, independent Python raw/clock/ownership audit/daemon cleanup PASS; legacy actual regression300/3 тоже PASS. [Evidence](t16-monotonic-relay-verification.md) сохраняет failed build driver attempts, Source/accuracy/science=false. Следующий gap — creator/общий runner/CLI/source/runtime/canonical integration и actual replicated-service SDK run. T16 IP; это не calibration/C_ref/precision/pilot приёмка.

23.10 native integration milestone [ADR0053](../adr/0053-native-monotonic-producer.md) выполнен: actual SDK→native owned ns probes/source→controller, typed stream/reference guards/cancel, independent raw HTTP/seed/clock/timeline audit.89client=89HTTP,planned90/D0/boundary≤1; synthetic admin, не эксперимент реальной деградации.260JS/stock-k6,363Python/2Windows skips, full Go/race и default stock regression PASS; [evidence](t16-native-monotonic-verification.md). Следующий gap — private relay/forwarder и общий runner/CLI/collect/source/runtime/canonical integration, затем calibration/headroom/precision/matched pilot. T16 In Progress. CI15da015 all3SUCCESS; новый milestone CI проверяется отдельно.

23.10 host-contract milestone по [ADR0052](../adr/0052-monotonic-producer-binding.md) выполнен: mono ns ledger/Bind, distinct DTO/schemas, Go/Python exact recomputation, actual Windows/Linux3HTTP probes, replay/order/epoch/units/unknown gates и full Go/race проверки; [evidence](t16-monotonic-binding-verification.md). Приёмка host primitive не закрывает T16: следующая задача — bound JS setup/Go stream+phase/private relay/explicit producer backend/provenance/readers и actual SDK owned run. C_ref/headroom/precision/pilot и main authorization прежние; CI20min timeout учтён отдельно от успешных functional steps.

23.10 текущий checkpoint: [ADR0051](../adr/0051-monotonic-direct-calibration.md) реализован и actual HTTP проверен: smoke1000/fast90000client+physical records,0drops, exact cohort/quantiles/hash/cleanup audit. Source=`k6_go_monotonic_spike_v1`, custom binary descriptor/SHA/read-only mount и late guards; default stock path regression PASS. Приёмка bounded direct milestone: 228Node/stock-k6 checks,359Python tests/2Windows skips, Go tests/vet/build/full+consumer race, actual raw check. [Полная evidence](t16-calibration.md). Следующая конкретная задача: scoped ADR общего monotonic binding→Go producer/runner→offline verifier/provenance→actual owned run, сохраняя legacy отказ от неизвестных markers. Далее normative calibration/headroom/precision/matched pilot. T16 In Progress; C_ref/null и gates не повышаются. Dated checkpoints ниже — история.

23.10 SDK clock tool готов как bounded feasibility: versioned Go overlays/JS fixture, Linux/WSL builder,8Go vectors,16focused Python checks и actual native/Docker4VU×1000readings PASS; same-host rebuild binary equal, all raw/manifest/SHA/cleanup verified. Natural-wall diagnostic16VU/8s:9349371pairs,4wall-negative/0mono-negative. [Evidence](t16-calibration.md), [tool](../../tools/k6-clock-spike/README.md). Приёмка этого шага не означает precision/pilot: default/main source прежний, native bound unknown. Следующая задача — explicit direct HTTP opt-in/source+anchor contract по ADR, затем общий binding/source integration. T16 In Progress; final C_ref=null.

22.10 clock-chain follow-up: отдельная8s Go-проба воспроизвела wall correction≈−1.933ms при monotonic positive; автор разрешил один short timesyncd trial, он выполнен и служба восстановлена active/running/enabled/readback. При stopped service сохранился common wall shift≈−2.4593ms. Все raw/source/binary/commands/SHA и negative finding — [evidence](t16-calibration.md). Новые service interventions не разрешены автоматически. Следующий scoped technical step — [monotonic producer feasibility plan](../architecture/calibration-plan.md), не замена clock semantics молча. Историческая grid clock eligibility unknown; storage/accounting PASS не precision PASS. T16 In Progress, H2 measurement-limited, C_ref=null.

22.10 актуальный checkpoint: [four fast generator attempts](t16-calibration.md) сохранены. Quota2CPU:2051drops/residual267; quota4CPU:D0/residual13. Общий zero-rate end guard [ADR0050](../adr/0050-generator-end-guard.md) дал P=A90000/D0 в двух repeats, но оба invalid по backward clock/C89999/exit110. Во втором diagnostic delta−1ms; профиль остановлен после двух consecutive invalid. Следующая зависимая задача — clock-chain diagnosis, explicit decision при смене измерителя и заранее записанный контрольный probe; не повторять до PASS. Short clock-only без regression не gate.198JS/k6 selftests,9real HTTP fixtures/offline schemas, Go producer clock/phase race и Python cross-checks, actual Compose functional PASS. Scientific/headroom/source/isolation flags не повышены, C_ref=null. Independent engineering продолжать; T16 In Progress.

22.10 следующий checkpoint: [preliminary grid](t16-calibration.md) завершена,8rates наreplica1/n1,128VU;86392global/57602measurement sends,0drops, actual overload сохранён.365pass/375fail имеют gap2.74% только для observed single runs; C_ref=null доthree-repeat/all-replica/headroom qualification. Immutable local raw/CSV/SVG/PNG/recipe/hashes и independent cleanup verified. Дальше generator headroom, остальные/четыре concurrent replica flows, normative repeats/warmup/clock и matched pilot; не начинать completed grid заново.

22.10 первый checkpoint (coarse grid уже выполнена выше): автор выбрал текущий Windows/WSL/Docker Desktop, local-only storage разрешено для ограниченных работ. [Direct adapter/фактический probe](t16-calibration.md), [scoped plan](../architecture/calibration-plan.md): replica1,c4/Q64/10ms,200rps,10+20s,32VU →6000global/4000measurement successes,0drops/errors,p99full12ms.344full Python PASS/1Windows skip до final ownership fix;25final focused PASS; native accuracy/headroom/host isolation не подтверждены, final C_ref=null. Не подменять нормативные three-repeat capacity/pilot первым успешным point. Независимый backup T15 не выполнен и по поручению автора не блокирует functional/limited pilot.

- **Описание:** direct replica/router/generator curves; precision gates, 5 s H1 samples, warmup, E09 rates и n10/20; default-only без tuning.
- **Цель:** выбрать реализуемый диапазон и план точности до main data.
- **Предусловия:** исправен end-to-end stack и validator.
- **Зависимости:** T11, T15, T18.
- **Приоритет / сложность:** P0 / L плюс машинное время.
- **Изменения:** pilot artifacts/precision evidence, C_ref, VU/resources, fixed n/warmup/rates и бюджет.
- **Приёмка:** C_ref policy-independent; headroom генератора; δ_native обоснована независимо от формата ns и проходит min(0.05ms,.005·min pilot p99 DAE/no_age) E01 α=.5 по ADR0002 либо H2 measurement-limited; при unknown bound нельзя делать вывод о5% non-inferiority; H1≥1000 отправок/5s; выбор E09 записан с hash provenance; условия main freeze явно оценены.
- **Проверка:** capacity/clock/raw review, rate/drops/visit counts, seed separation; CI precision assessment по contrasts, не выбор победившей формулы.

## T17 — Реализовать проверяемую аналитику

28.10 [ADR0063/V01 verification](t17-capacity-verification.md): strict auxiliary calibration reader, fresh metrics/raw replay и shared immutable analysis/figure publisher реализованы.425full Python OK/3Windows skips,26shared focused/8final PASS; actual staged2raw replay/late guards/normal CLI/visual PNG/storage verify PASS. Acceptance: exact plan/producer/client/physical joins, unavailable rows с причинами, resource/timing/path series separation, null latency без successes, all science flags false, no overwrite/late mutation и byte-repeat exports.11adapters; V08, complete eligibility/clean reproduction открыты. T17 IP.

22.10 physical class diagnostics/V05 дополнены по [ADR0049](../adr/0049-physical-class-diagnostics.md), actual evidence в [PROJECT_STATUS](../../PROJECT_STATUS.md).339full Python tests OK/1Windows skip до final labels,2final figure checks и8Go-config scenario checks PASS. Real E11 functional с90measurement requests прошёл raw/identity/timeline/cleanup и новый analyze_run adapter; prior3m attempt aborted сохранён. Это не pilot/scientific result. Acceptance: boot/request/class joins, all-started errors включены, non-started/zero/unknown раздельны, nominal exposure не measured floor, cohort service-time share не utilization. V01/V08/eligibility/clean reproduction ещё нужны; T17 IP. Независимый критический путь — проверить T18 gaps и подготовить T16 после выбора хоста.

Актуально22.10: [ADR0048](../adr/0048-secondary-analysis-figures.md), [evidence](t17-secondary-verification.md). V06/V09 добавлены,329full Python tests OK/1Windows skip до final order/layout change и24focused после него. Canonical/rate/policy/pair/coverage negatives, n10/20, whole-block exploratory CI, Go24synthetic runs и immutable figure CLI проверены. Acceptance: α/grid/source refs и actual measurement rps раздельны; exact registered delta/common config/attempt identity; no subset CI при missing blocks, no primary decision из exploratory effects. Далее physical class diagnostics, V01/V08 из calibration/overhead inputs, eligibility/clean reproduction. T17 IP; нижние записи — история.

Коррекция22.10: [ADR0047](../adr/0047-single-age-diagnostics.md), [verification](t17-router-diagnostics-verification.md). Single variant сохраняет age term; m=1 — отдельный случай без pair flags.33focused Python и Go fake-clock/race checks PASS, negative reasons проверены отдельно. Приёмка: valid single pair flags допускаются, missing age change остаётся censored, не not_applicable; exploration/non-DAE/changed-without-active по-прежнему rejected. Go production/научные endpoints не меняются.

Актуально22.10: raw event adapters V03/V04/V05 реализованы по [ADR0046](../adr/0046-raw-event-figure-inputs.md), [evidence](t17-event-figures-verification.md).317full Python tests OK/1Windows skip до финальных полей;17focused после age counts.8Go scenarios/12transitions, immutable batch/figure CLI и actual retained90clients проверены. Следующие задачи: V06/V09 с exact config/pairing, physical E11/E11b class queue/occupancy, V01/V08 из calibration/overhead inputs; complete eligibility и clean reproduction. Acceptance требует явных missing reasons/наблюдённых0, раздельных denominators receipts/sampled traces, grouped successful full-call ECDF/error mass, no averaged p99/subset CI и immutable publication. T17 IP, нижние dated записи — история слоёв.

22.10 figure pipeline step1 готов: [ADR0045](../adr/0045-descriptive-figure-artifacts.md), [evidence](t17-figures-verification.md).7new/307full Python tests OK/1Windows skip; final focused/render checks после nonnegative axes/PNG metadata. Implemented adapters V02/V07/V10/V11/V12; остальные7IDs и complete eligibility/clean reproduction открыты. Реальные retained artifacts и явно labelled synthetic DTOs проверены без workload runs; publication/verify только descriptive/storage. T17 IP, не закрывать по5adapters.

22.10 age/health clock diagnostics готовы: [ADR0044](../adr/0044-router-clock-diagnostics.md), [evidence](t17-router-diagnostics-verification.md).10new/300full Python tests OK/1Windows skip,23focused после metadata annotation, Linux focused Go race и actual DTO cross-language check;8canonical configs/retained raw/immutable CLI regression проверены. Conditional translation не absolute accuracy; first-age ambiguity/censoring и health absence различаются. Далее complete eligibility/V01–V12/clean reproduction; T17 IP.

22.10 immutable analysis CLI готов: [ADR0043](../adr/0043-immutable-analysis-cli.md), [evidence](t17-analysis-cli-verification.md).9new/290full Python tests OK/1Windows skip; raw/evidence/output preflight, no overwrite, exact repeatability, late raw/source/capture rejection после staging/fsync и actual CLI batches проверены. Verify только storage; independent precision/measurement/freeze/exclusions не подтверждены. Далее eligibility, age/health clocks и V01–V12/clean reproduction; T17 IP.

22.10 E08 lag/oscillation/overshoot и post-event overshoot готовы по [ADR0042](../adr/0042-temporal-diagnostics.md), [evidence](t17-periodic-verification.md).281full Python tests OK (1 Windows skip);8Go-config synthetic scenarios,96periodic bins/16plateaus/8cycles, known10s lag, missing/constant/ties/end-tail и late mutation проверены. Это descriptive diagnostics, не scientific accuracy/causal delay. Далее eligibility, age/health clocks, immutable CLI/V01–V12; T17 IP.

22.10 operational stabilization/censoring готов: [evidence](t17-transitions-verification.md), [ADR0041](../adr/0041-operational-stabilization.md).9new/272full Python tests OK;7Go scenarios/12synthetic transitions/whole-batch regression и retained functional raw проверены. Stable/unknown/failed reference, observed0/right-censored/unavailable и future-reference timing различаются; source/scientific gates не повышены. Далее eligibility, E08/age/health diagnostics, immutable CLI/figures; T17 IP.

21.10 external provenance glue готов: [evidence](t17-analysis-evidence-verification.md), [ADR0040](../adr/0040-analysis-external-provenance.md).7new focused/263full Python tests OK; actual compiler replay и retained source binding, known/cached/late proof failures и reference mutation проверены. Source/pair flags отражают доказанное происхождение, не nominal coverage/precision/scientific decision. Далее measurement/exclusion/freeze eligibility, stabilization/censoring/immutable CLI/figures; T17 IP.

21.10 whole-batch descriptive pairing готов: [evidence](t17-batch-analysis-verification.md), [ADR0039](../adr/0039-whole-batch-primary-analysis.md).7focused/256full Python tests OK; actual Go metadata→3synthetic batches/11raw runs/13paired variants, Linux focused race и cross-platform path mapping проверены. Whole-attempt/all-member validity и nominal coverage не заменяют scientific/source/precision/exclusion prerequisites; partial n не получает subset inference. Далее external proof/eligibility integration, stabilization/censoring/immutable CLI/figures; T17 IP.

21.10 fresh raw run adapter готов: [evidence](t17-run-inputs-verification.md), [ADR0038](../adr/0038-primary-run-analysis-inputs.md).12focused/249full tests OK, Go→5closed synthetic raw→13paired variants и actual retained functional cohort проверены. Это per-run descriptive inputs; whole-batch selection/pair identity, combined mandatory sensitivity/eligibility, adaptation/censoring/immutable CLI/figures остаются обязательны. T17 IP; нижние пункты — история слоёв.

21.10 numeric contrast/guard/precision layer готов: [evidence](t17-contrasts-verification.md),18focused tests, actual Go→Python configuration comparisons. Source/precision/pair/frozen eligibility не выводятся из numeric rule. Следующая реализация — fresh paired artifacts и combined sensitivity/eligibility driver; далее adaptation/censoring/CLI/V01–V12. T17 IP. Нижние пункты — история слоёв.

19.10 shared block bootstrap calculation готов: [evidence](t17-bootstrap-verification.md), whole-block resampling/percentile ranks/null preservation и численные boundary tests. Provenance и scientific decisions не заявлены. Следующая реализация — matched contrasts/precision/guards, затем adaptation/censoring/analysis CLI/figures. Нижний пункт — предыдущий cohort milestone.

19.10 первый слой готов: [cohort evidence](t17-cohorts-verification.md), [план](../architecture/analysis-plan.md). Pure nearest-rank/cohorts/SLO sensitivity с explicit count provenance, known synthetic calculations и actual functional count agreement; scientific inference ещё отсутствует. Следующий шаг paired contrasts/bootstrap/guards, затем stabilization/censoring и CLI/figures. T17 In Progress, не закрывать по cohort calculator.

- **Описание:** cohorts, quantiles, paired bootstrap, adaptation/censoring и figures из raw.
- **Цель:** получать выводы воспроизводимо и без ручных исправлений.
- **Предусловия:** схемы и тестовые fixtures известны; реальные результаты для разработки не нужны.
- **Зависимости:** T02, T15.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** analysis package/lock, CLI, tests, V01–V12 generation.
- **Приёмка:** H1/H2 matched no_age, H3 Peak; правильные 5/60s окна и native/full-call интервалы; nearest-rank, whole-block CI/guards/sensitivity; null/censoring не подменены нулём.
- **Проверка:** ручные contrast fixtures, near-SLO ±1ms, native δ ratio и nonpositive denominator, boundary sensitivity, all-errors/empty-tail; deterministic output hashes.

## T18 — Проверить интеграцию и изоляцию эксперимента

22.10: [gap audit/evidence](t18-integration-verification.md) — все12profiles получили HTTP E06a/all-down/recovery и concurrent/cancel/drain checks, Go/race/vet/build/consumer PASS;7real Compose defaults по89terminals и separate cleanup audit PASS. Clean code checkout повторил actual E11 analysis. Общие scientific gates/O08 не повышены, Issue остаётся In Progress до полной приёмки; не повторять эти проверки без новых изменений. Автор выбрал текущий ПК и local-only experiment-data для functional/limited pilot; отсутствие independent backup не блокирует T16, до main оценивается отдельно.

- **Описание:** короткие functional runs для всех policies, faults/cancel/all-down, dependency boundary audit.
- **Цель:** устранить ошибки стенда до пилотных измерений.
- **Предусловия:** политики, runner и artifact verification готовы.
- **Зависимости:** T11, T15.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** E2E tests и validation report, список устранённых дефектов.
- **Приёмка:** AC02–AC08, external API lifecycle, no oracle/retries/race/losses; E06a/E06b/all-down/cancel correctness; Peak reads и observer invariance проверены.
- **Проверка:** AC02–AC08, race/stress, известные fault timelines; тестовые цифры не помечать research results.

## T19 — Заморозить основной протокол

- **Описание:** заморозить protocol2 default-only, n, windows, matched params, precision, matrix/paired order, seeds, exclusions и полный runtime/storage budget.
- **Цель:** предотвратить подгонку исследования после данных.
- **Предусловия:** pilot и аналитика приняты; hardware calendar доступен.
- **Зависимости:** T16, T17.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** preregistration document, frozen configs и git tag; experiment_id.
- **Приёмка:** O04/O07 решены: main H2 допускается только при precision gate; H1 sample/timeline gate; S1–S7 counts и E10 отдельны; H1/H2/H3 boundaries и guards однозначны; все variants включены в order schedule; final E09 rates/source и registration SHA256 включены в frozen configs/manifest, hashes перепроверены; n/warmup90или180/drain5/cooldown30 совпадают с registered plan. Registered kind сам по себе не закрывает AC10.
- **Проверка:** checklist API/baseline/measurement/causality; config-diff и runner plan; timestamp/tag до main.

## T20 — Выполнить основную сравнительную серию

- **Описание:** выполнить frozen S1/S2/S3/S5 workload matrix; S4 variants планировать совместно с T21 внутри тех же paired blocks.
- **Цель:** получить полный набор сравнительных данных.
- **Предусловия:** T19 freeze и заранее подготовленные configs всех matched variants; свободные ресурсы.
- **Зависимости:** T19.
- **Приоритет / сложность:** P0 / L; общее время всех S1–S7 по scenarios, не прежняя полная матрица.
- **Изменения:** raw archive, manifests, valid/invalid index, coverage matrix.
- **Приёмка:** все назначенные cells покрыты; H1 no_age присутствует в S1; configs не менялись; invalid attempts/backup сохранены; coverage не скрывает проигрыш.
- **Проверка:** runner verify, coverage audit, sample raw reconciliation, отсутствие пропущенных неудачных cells.

## T21 — Выполнить абляции и негативный контроль

- **Описание:** анализ matched age из S1 и выполнение S4/S7, включая Peak+age, single, matching ε0 и E11b; исходный E11 уже в S1.
- **Цель:** проверить вклад механизмов и возможный вред age.
- **Предусловия:** все variant configs frozen; orchestration согласована с T20.
- **Зависимости:** T19.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** ablation artifacts, V09 и negative-case tables.
- **Приёмка:** S1 данные не запускаются и не считаются повторно; mechanism variants перемешаны с defaults по frozen schedule; 5% intrinsic violations E11 отделены; отрицательные эффекты сохранены.
- **Проверка:** config diff audit, class counts, paired analysis.

## T22 — Измерить накладные расходы

- **Описание:** E10 microbench, fast HTTP, observer-effect и lean accounting baseline.
- **Цель:** отделить selection cost, instrumentation и proxy transport.
- **Предусловия:** workload/state fixed; CPU pinning доступен либо ограничение записано.
- **Зависимости:** T19.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** benchmark artifacts, profiles, allocations, CPU/request и lock wait figures.
- **Приёмка:** E10 matrix/counts по scenarios, H5 N4/concurrency64, Complete включён; CPU/accepted/terminal/success, allocation/memory/lock wait и instrumented/lean costs; нет вычитания независимых p99.
- **Проверка:** profiling review, instrumented/noninstrumented paired runs и benchmark setup audit.

## T23 — Проверить CPU-профиль и чувствительность

- **Описание:** S6 CPU transfer E01/E05a, G3×5, отдельная calibration; workload N2/8 отложен и не блокирует protocol2.
- **Цель:** оценить пределы переноса результатов timer-модели.
- **Предусловия:** sensitivity plan frozen, ресурсы достаточны.
- **Зависимости:** T19, T20.
- **Приоритет / сложность:** P1 / L плюс машинное время.
- **Изменения:** independent profiles/data, comparison tables и validity discussion.
- **Приёмка:** фиксированный CPU work, отдельная C_ref/population, оба профиля покрыты; N sensitivity не заявлена выполненной и не добавлена скрыто.
- **Проверка:** output checksum CPU workload, resource traces, separate analysis populations.

## T24 — Сформулировать результаты и ограниченные выводы

- **Описание:** H1–H5, guardrails, trade-offs, validity и сопоставление с prior art.
- **Цель:** превратить данные в защищаемый исследовательский результат.
- **Предусловия:** main/ablation/overhead/sensitivity завершены и проверены.
- **Зависимости:** T20, T21, T22, T23.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** results report, effect tables/figures, hypothesis verdicts и limitations.
- **Приёмка:** claim→artifact для каждой цифры; H1/H2 age attribution отдельно от H3 full-policy; native timing не end-to-end; R17 учтён; CI/invalid/negative controls и границы практической пользы опубликованы.
- **Проверка:** claim-to-artifact traceability и review научного руководителя по возможности.

## T25 — Независимо воспроизвести процедуру

- **Описание:** чистый checkout, восстановление artifacts, полный rerun analysis и выбранных сценариев.
- **Цель:** проверить переносимость инструкции и качество evidence.
- **Предусловия:** frozen analysis и доступ к архиву.
- **Зависимости:** T24.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** reproduction report с окружением, командами, hashes и расхождениями.
- **Приёмка:** analysis всех figures regenerated; внешний consumer routing работает; E01/E05a/E07 повторены для G4 по3 paired blocks (36 reproduction runs отдельно от468); для нового hardware своя calibration; это replication check, не новые confirmatory n.
- **Проверка:** другой checkout/исполнитель; для другого hardware своя calibration и отдельные CI.

## T26 — Подготовить пояснительную записку

- **Описание:** введение, обзор, архитектура, реализация, методика, результаты и заключение.
- **Цель:** документировать личный вклад и доказательства по требованиям вуза.
- **Предусловия:** известны нормативы и результаты; черновики глав можно вести раньше.
- **Зависимости:** T24, T25.
- **Приоритет / сложность:** P1 / L.
- **Изменения:** финальная записка и приложения, согласованная библиография.
- **Приёмка:** все утверждения с источниками/evidence; preliminary нормы заменены подтверждёнными; никаких придуманных результатов.
- **Проверка:** results checklist, bibliography/link audit, review руководителя.

## T27 — Подготовить защиту и демонстрацию

- **Описание:** slides, компактная demo, ответы на критику, offline fallback.
- **Цель:** понятно защитить метод, вклад и ограничения.
- **Предусловия:** выводы и записка готовы.
- **Зависимости:** T26.
- **Приоритет / сложность:** P1 / M.
- **Изменения:** slides/demo script, recorded artifacts и rehearsal notes.
- **Приёмка:** регламент согласован; demo воспроизводит проверенный сценарий, не заменяет статистику; есть объяснение отрицательных результатов.
- **Проверка:** репетиция на целевом устройстве, offline opening и тайминг.

## T28 — Финальный аудит и передача

- **Описание:** проверить evidence, доступность приватного репозитория/архива, документацию и статус задач.
- **Цель:** завершить проект без скрытых хвостов.
- **Предусловия:** система, исследование и материалы защиты готовы.
- **Зависимости:** T25, T26, T27.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** final release/tag, updated README/status/handoff и closed issues с evidence.
- **Приёмка:** AC01–AC15 выполнены либо допустимые отклонения согласованы; public consumer API, protocol2 traceability и приватность проверены; issues закрыты только с evidence.
- **Проверка:** clean clone, checksums, repository visibility, final checklist и backup restore.
