# Передача проекта GPT-6.1 Sol — protocol 2

Дата передачи: 09.10.2026. Исходная документация скорректирована после аудита в 421dc73. Затем автор отдельно разрешил инженерную реализацию; текущий прогресс и выполненные проверки — PROJECT_STATUS.md. Порядок ниже остаётся источником требований. Main confirmatory budget согласуется отдельно. [ADR0002](docs/adr/0002-clock-and-epoch-implementation.md) отвечает на два вопроса инженерного старта: H2 precision reference по matched pair и old-epoch pending.

## 1. Цель и результат

ВКР: «Разработка и экспериментальное исследование методов адаптивной маршрутизации запросов в реплицированном сервисе при изменяющейся нагрузке». Практический результат — переиспользуемая Go-библиотека routing и HTTP-router, демонстрирующий её в воспроизводимом стенде. Научный вопрос — когда pending age полезен сверх того же latency estimator и когда вреден при параллельной обработке и неоднородной стоимости.

DAE — экспериментальная комбинация известных механизмов, не обещание нового универсально лучшего алгоритма. Hellemans–Van Houdt — близкий обязательный предшественник. При отрицательном результате сравнить размер эффекта, неопределённость, стоимость и наблюдаемый механизм; не переименовывать проигрыш в новизну.

## 2. Принятая архитектура

Один Go router, HTTP/1.1 POST /v1/work, одна upstream attempt, статический N4, bounded FIFO Q64/c4 на реплику. Общие transport, deadlines, admission, accounting и health. Go runner запускает Compose/k6 и управляет timeline. Prometheus/Grafana — только диагностика, Python — offline analysis immutable raw. Delay workload mean10 ms и ограниченная CPU transfer серия.

Публичный package routing находится вне internal. Balancer владеет policy, RNG, epochs, healthy pool и pending leases; HTTP/probes/URLs/Prometheus/runner снаружи. Контракты [public-api](docs/architecture/public-api.md) и [interfaces](docs/architecture/interfaces.md) определяют New/Pick/Complete/SetAvailable/Snapshot/Close, ownership и errors. Snapshot не меняет Peak state. После Close новые Pick запрещены, existing leases должны завершиться; context timeout не скрывает утечки.

Нет retries/hedging/autoscaling/gRPC/БД/нескольких routers. Production-ready статус не заявляется. Один mutex выбран сознательно; lock wait и стоимость общего pending tracking измеряются отдельно.

## 3. Обязательный порядок чтения

1. AGENTS.md, PROJECT_STATUS.md, этот handoff.
2. [ADR0001](docs/adr/0001-audit-revision.md), [problem statement](docs/research/problem-statement.md), [hypotheses](docs/research/hypotheses.md), [contribution](docs/research/contribution.md).
3. [literature review](docs/research/literature-review.md), [related work](docs/research/related-work.md), [references](docs/research/references.md), особенно R06/R16/R17.
4. architecture: system-overview → components → public-api → interfaces → algorithms → data-flow → design-decisions.
5. requirements: functional → non-functional → technical-specification → acceptance-criteria.
6. experiments: configurations → metrics → scenarios → methodology → statistical-analysis → reproducibility → expected-visualizations.
7. development: tasks → milestones → testing-strategy → implementation-guide → definition-of-done → roadmap → github-tracking.
8. thesis-планы и checklist; нормы кафедры пока предварительны.

Формулы/метрики/API читать по каноническим документам, не восстанавливать по старому handoff из истории Git. Архитектурные решения приоритетнее кратких текстов Issues; обнаруженное расхождение исправлять до зависимого кода.

## 4. Последовательность реализации

Точка продолжения после [ADR0035](docs/adr/0035-prepared-inputs-and-batch-manifests.md): PreparedBatch сохраняет exact plan/templates/registration metadata в batch-inputs.json до dispatch; `canonical_manifest.seal_batch_run` заново проверяет batch/raw и заполняет известные series/block. [Evidence/команды](docs/development/t15-prepared-inputs-verification.md). Следующая конкретная задача — независимая проверка compiler/registration provenance: связать captured inputs с закреплённым compiler source и воспроизвести full plan/selected resolution; нестандартный E09 требует повторной проверки referenced pilot raw, не только selection JSON. Сейчас plan_provenance UNKNOWN намеренно; не повышать его по metadata hashes или вызову того же текущего BuildPlan без source binding. Сначала scoped план границы evidence и negatives, затем реализация на существующих exact snapshots, без второго planner/архиватора.

Reuse verify_batch/audit_and_publish_batch/verify_index, verify_run и seal_run/seal_batch_run/verify_envelope. Все slots/attempts/reports сохраняются; cached index только storage-only; external exclusions не аттестованы callback. Functional/legacy без captured identity получают null, source commit только из source binder, обязательные unknown дают unsealed. Late source guards после staging verification/fsync обязательны и для index, и для canonical envelope. T14/T15 In Progress до всей приёмки; далее T17/T18/T16 в заданном порядке зависимостей, main budget отдельно. Более ранние «следующие шаги» ниже — хронология, не повторная реализация готового.

Текущий шаг после ADR0032: reuse scripts.runtime_resources/audit_reader и producer-clock-origin.json; [actual evidence и ограничения](docs/development/t15-runtime-resource-verification.md). Full multi-domain consistency verifier готов, фактические machine/resource/coverage prerequisites на shared Windows/WSL2 host остаются UNKNOWN, а не пройдены. Следующая конкретная задача — canonical manifest/seal: build только из проверенного evidence, при обязательных unknown выдавать unsealed report, не guessed machine fields. Затем native/batch verification и per-attempt index. До main отдельно устранить/зарегистрировать реальные measurement prerequisites по T16/T19; не повышать coverage threshold по main data.

Актуальный шаг15.10.2026: ADR0031 client и periodic supplementary generator/auxiliary collector реализованы; [normal/fault/interrupt evidence](docs/development/t15-engine-stats-verification.md). Reuse newEngineStatsClient/Read, startComposeEngineRuntime и audit_engine_collection; optional body id не заполняется из request, cgroup memory не RSS. Atomic generator publication учитывает in-flight start/completion races без retry; unknown/aborted остаются unknown/aborted. Следующая конкретная задача — full multi-domain runtime/resource coverage verifier с explicit functional/pilot/main policy, затем canonical manifest/native-batch/index. Stream consistency не означает coverage/resource/science proof; T15 In Progress. Более ранние «следующие шаги» ниже читать как историю milestones, не повторную реализацию готовых слоёв.

ADR0026 step2 owned generator inputs и ADR0027 runner executable/committed compiler/full dependency binder реализованы; [source commands/evidence](docs/development/t15-source-binding-verification.md). Reuse build_runner/bind_source и optional verify_run evidence options, не писать второй binder. Actual committed58389f1 compiled CLI/full-chain source PASS, corrupted runner copy rejected; generator4drops failed отдельно. CI58389f1/38465429946 и b5010d5/38466254542 all3SUCCESS. Source pass не повышает runtime/precision/science.

ADR0028 runtime observer cgroup1/2 и admin endpoint/independent schema audit готовы; [actual evidence](docs/development/t15-runtime-observation-verification.md). Reuse RuntimeObserver/RuntimeRecord/audit_runtime_observation. Следующая конкретная задача — интеграция owned RunCompose before/periodic/after capture + resource-samples.jsonl и engine/runner-host/generator domains, cancellation/join/coverage, offline runtime verifier по [плану](docs/architecture/runtime-evidence-plan.md). Не выдавать endpoint или inspected leaf limit за global resource/isolation proof. Затем canonical manifest и native/batch/index. Новый reader milestone hosted CI проверить после push; T15 IP.

Следующий шаг source binding по [ADR0026](docs/adr/0026-owned-run-image-binding.md): settings capture уже сохраняет image_id всех services и app entrypoint/command, exact owned fixture проверен; [evidence](docs/development/t15-owned-image-identity-verification.md). Затем committed immutable load scripts для generator и offline dependency verification app+generator. Старые settings без image_id остаются unknown; нельзя выводить source pass из requested compose image. CI38420728743/fdefe14 failed на export-root identity; config-digest fix проходит synthetic tests, hosted подтверждение проверять отдельно.

Committed snapshot/build evidence реализован в `scripts.build_provenance`: [ADR0024](docs/adr/0024-committed-build-provenance.md), [команды/evidence](docs/development/t15-build-provenance-verification.md). Actual binary metadata/hash mapping добавлен в `scripts.image_binary_provenance` по [ADR0025](docs/adr/0025-image-binary-provenance.md), [evidence](docs/development/t15-image-binary-verification.md): три ELF из image8a171ccd имеют observed Go1.27.2. Старый build proof остаётся compiler_verified=false; новый append-only binary proof compiler_verified=true. Следующий шаг — owned run source/image binding, runtime capture и canonical manifest; этот capture сам по себе не source/runtime/scientific pass. T15 IP.

CI38416134259/b514ee8 завершён failure: general verifier корректно отклонил functional run с15drops (planned390/actual375/gap0). `tests.observed_run_check` проверяет именно quality-invalid отказ при остальных pass gates; production verifier и scientific gate не ослаблены. Новый hosted CI проверять по точному commit, не переименовывать старый failure в success. До научной серии T16 должен отдельно подтвердить generator capacity.

Observed Compose `scripts.verify_run` реализован; commands/limits и actual reports в [T15 evidence](docs/development/t15-retention-verification.md). Reuse strict parser/reconciliation/ResolveLoad projection и separate pass/fail/unknown gates. Native/batch verifier и canonical seal/provenance пока open; не трактовать CLI exit0/physical stdout pass как scientific eligibility. Storage5b9c622/CI38408502695 all3success.

T15 bounded retention реализован: [команды/проверки](docs/development/t15-retention-verification.md), [ADR0023](docs/adr/0023-artifact-verification-and-retention.md). Reuse inventory/archive/verify/restore; не делать второй архиватор. Следующий шаг — general verify_run с независимыми gates, затем new clean-build provenance/canonical manifest/batch index. Retention research_results=false; наличие matching SHA не доказывает source/runtime/precision. T14 CLI80bb49a/CI38403529831 all3success; T14/T15 остаются IP до полной приёмки.

Serial runtime/owned adapter/functional fixtures и [batch CLI](docs/development/batch-cli.md) готовы. `batch-plan`/`run-batch` reuse frozen schedule и BatchRunLimits, preflight всех configs/reserves; IO/cancel/unknown cleanup не отдавать exclusion classifier. Actual API/CLI normal и interruption прошли независимые raw/ledger/daemon audits; c5f31c3 CI all3success. CLI fresh review два P2 исправлены RED→GREEN, ledger write failure проверен. Следующая конкретная работа — T15 general verifier/source/runtime/completeness, без scientific eligibility до gates. Exact hosted CLI commit проверять отдельно; partial review предыдущего fixture milestone не выдавать за завершённое.

Batch preparation реализована по [ADR0022](docs/adr/0022-serial-batch-and-budget.md), [tests/evidence](docs/development/t14-batch-preparation-verification.md). Reuse NewPreparedBatch/Schedule/Resolve; только whole CellKey/Block groups, immutable templates, conservative two-attempt budgets. Не превращать preparation или functional completed в scientific validity. Compose receipt reserve теперь16KiB+512×N, native16KiB; не возвращать fixed16KiB для большого SHA map.

CLI `experiment run-compose` добавлена поверх RunCompose; [команды и границы](docs/development/compose-run-cli.md). Loader сохраняет process events; native loader остаётся state-only. Reuse strict image lock и fresh held-port allocation; не восстанавливать настройки через CLI policy overrides. Hosted CLI3f8d249/CI38271315160 и batch preparation3dae2c9/CI38274875064 all3success. Batch CLI ещё требуется.

RunCompose single-run API реализован и проверен normal/state+stop-start/parent interruption; [evidence](docs/development/t14-compose-run-verification.md). Reuse API и строгие startup observations, не писать ещё один coordinator. Флаги eligibility/resource/source/physical/measurement-completion false. Readiness/HostConfig/startup и execution status не scientific seal. Fresh review выполнен, три P2 исправлены с negative tests и actual race fault run; hosted проверки прошли. T14 пока IP.

Reuse ComposeOwner.VerifySettings и waitComposeReadiness перед arrivals: actual HostConfig/network/ports/mount permissions против spec, no Env dump, untranslated source equality отдельный bool; relay strict run/auth echo. Затем ещё mandatory boot/startup diagnostic+hash/GOMAXPROCS и Initial ACK. Generator endpoint уже полный `/clock/v1/probe`, не добавлять path повторно. RunCompose уже выполняет эту последовательность; helpers не делают resource_verified или seal true.

Generated deployment/base owner — [ADR0021](docs/adr/0021-owned-compose-execution.md), [проверки](docs/development/t14-compose-owner-verification.md). Reuse BuildComposeDeployment/NewComposeOwner/Create/Start/Cleanup; Start запрещает generator, его запускает только StartDockerProducer. New owner требует exact compose.json и input/resolved-config.json, свежий project и inspected image IDs; IO callback bounded, ctx deadline обязателен. Private root0700/input0755/staging и explicit nonroot UID/GID защищают source и позволяют host collector читать output. CreationVerified не означает resource/readiness/measurement validity. Coordinator/collector и readiness/initial ACK/clock/producer/events/joins интегрированы; далее batch/repeats/T15 и runtime/source proof. Не пересоздавать готовый owner и не выдавать его за весь runner.

Service config execution готова по [ADR0020](docs/adr/0020-service-config-projection.md), [проверка](docs/development/t14-service-config-verification.md). Общий creator должен сохранять exact normalized Config, передавать router/replica `--config` и явные identity/deployment/raw-path flags, сравнивать ARR_SERVICE_CONFIG с ожидаемой projection/hash/GOMAXPROCS. Не реконструировать policy через ConfigFor и CLI overrides. Initial_states остаются Controller ACK; диагностический hash не seal/resource proof. Health timeout строго меньше interval. Creator/single-run API/CLI интегрированы; далее batch/repeats/O08/T15 и provenance/runtime, без повторной реализации готовых adapters.

Docker producer lifecycle реализован по [ADR0018](docs/adr/0018-owned-docker-producer.md); private clock relay/host forwarder/CLI — по [ADR0019](docs/adr/0019-container-clock-relay.md), [actual fixture evidence](docs/development/t14-container-clock-verification.md). Reuse StartDockerProducer и RunClockForwarder с owned host ProducerClock; не оборачивать Docker CLI в NativeProducer. Owned creator и single-run интегрированы; следующий prerequisite — batch/repeats/T15, provenance/runtime resources. Generator остаётся на internal clock network; control bridge содержит только helper с host127.0.0.1 publication. Adapter сам не создаёт/удаляет контейнеры, passive anchor без probes не scientific binding. Forwarder failure invalidates run; narrow conditional interval не precision proof. Ошибка cleanup не означает отсутствие работающего процесса.

После авторизации разработки: **T01 → T02 → T03 → T06 → T04 → T05 → T07 → T08 → T09 → T10 → T11**. Библиотечный lifecycle T06 теперь предшествует HTTP integration T05; его можно проверять без сети.

Затем T12 → T13 → T14 → T15 → T17 → T18 → T16 → T19. Аналитику проверять на ручных fixtures до pilot; T16 требует работоспособной измерительной цепочки, а не только запущенных процессов.

После freeze T20/T21 выполняют **общий заранее перемешанный schedule** main и mechanism variants, чтобы paired comparisons не разделялись по дате/порядку. T20 отвечает за S1/S2/S3/S5, T21 — S4/S7 и анализ ablations из S1. T22 — E10; T23 — S6. После них T24 → T25 → T26 → T27 → T28. Полные dependencies/acceptance каждого T-ID — tasks.md.

MVP — правильный public lifecycle и RR/Random HTTP path. Не начинать с DAE, оставляя reserve/cancel/complete непроверенными.

Точка продолжения 11.10.2026: T01–T13 и T14 planner/config/job/functional Compose проверены. Controller ACK/timeline и OwnedDocker ProcessControl реализованы по ADR0011/0012; [real Docker evidence](docs/development/t14-docker-verification.md). Actual k6 source marker/setup probes и ProducerClock.Bind реализованы по [ADR0013](docs/adr/0013-producer-clock-binding.md), проверены с native pinned k6; [clock evidence](docs/development/t14-producer-clock-verification.md). Raw boot correlation готова по ADR0014; NativeProducer/private loopback listener/bounded stream реализованы по ADR0016 и используются actual k6 phase fixture; evidence: docs/development/t14-native-producer-verification.md. Следующий этап — общий run/collect, owned Compose/Docker producer, resource/lifecycle/repeats/interruption и T15 artifacts; scientific active-kill accounting/O08 проверяется отдельно. Не повторять готовые модули. Initialize требует всех ACK/recorder success до warmup; один fresh run/controller. RunProducerEvents по ADR0015 связывает owned source, пишет binding callback перед monotonic barrier и сохраняет not-attempted faults при отмене прогрева; native live evidence: docs/development/t14-phase-verification.md. Bind возвращает estimated monotonic origin и unknown uncertainty: conditional width не accuracy. Unknown anchor error запрещает H1 claim; native H2 gate открыт. Stop/start по full owned IDs с context/daemon/run/role/admin binding проверками, Start не означает readiness. CLI overhead не precision evidence; при смене published port run invalid. Полные gates/CI/Issues — PROJECT_STATUS; T15 добавляет completeness/seal.

Ревью T13/T14 учтено в [ADR0007](docs/adr/0007-plan-registration-and-error-status.md): clientEvent проверяет таблицу HTTP status/error_code, включая503/unavailable; несовпадения дают invalid_response. Planner имеет budget/preliminary и registered режимы. Для registered использовать LoadRegistration→Options→BuildPlan или CLI `plan --mode registered --registration <path.json>`; n/phases/seed/rates берутся из strict файла, любые budget flags запрещены. Не восстанавливать E09 defaults в будущем resolver: final e09_rates, registration_sha256 и e09_source должны попасть в frozen config и T15 manifest. Нестандартная сетка требует hashed pilot selection+inputs; schema validation не проверяет существование/хеши и не подтверждает научную корректность выбора. T15/T19 обязаны повторно проверить evidence hashes. Registered plan не означает scientific freeze, разрешение main или precision gate passed.

[ADR0009](docs/adr/0009-config-load-resolution.md) и [config evidence](docs/development/t14-config-verification.md): `experiment validate --config` принимает JSON/YAML; `resolve` дополнительно требует run-id и endpoint, по умолчанию warmup90/drain5. Output содержит explicit config, pinned k6 load-plan и проектные measurement offsets, research_results=false. Не подменять фактический t0 этими offsets. Hold/ramp явны; config stages описывают measurement, warmup добавляется resolver:30s при α=.3, затем60/150s при initial rate. YAML hidden settings запрещены, uint64 seeds и нулевые beta/epsilon сохраняются. Canonical jobs уже разрешаются через resolve-job/NewJobResolver; initial states E04/E07 представлены явно, final E09 provenance сохраняется (ADR0010, t14-job-verification). Следующая конкретная работа T14: запуск с initial-state ACK до warmup, measured barriers, fault send/ack/process stop-start, bounded ingestion и safe repeats. C_ref/VU/resource provenance ещё не подтверждены. Не выводить eligible=true по одному успешному validate/resolve.

11.10.2026: `RunNative`/`experiment run-native` готовы по [ADR0017](docs/adr/0017-native-run-coordination.md), [API/CLI evidence](docs/development/t14-native-run-verification.md). Reuse exclusive budgeted artifacts, boot/readiness, initial ACK, concurrent event/producer joins и partial receipt. Purpose=functional, только state events и caller-owned endpoints. Receipt не T15 seal: science/precision/physical/resource flags=false, completion relation diagnostic, measurement_completion_verified=false. Далее owned Compose/Docker producer и общий run/collect с проверкой measurement window/resources/lifecycle/provenance/repeats; T14 открыта.

## 5. Обязательства по algorithms и причинности

Все A01–A07 реализуются, но не образуют полное произведение со всеми сценариями. Каноническая пара IDs (algorithm,variant) задаёт default/no_age/single/no_explore/with_age.

A06 — source-pinned scalar Finagle PeakEwma + Ema: zero/cold state, immediate peak, state-mutating Observe(0) на решающем чтении, **без floor10 ms**. Использовать обе ссылки R06 и ручные трассы algorithms.md. Наши HTTP lifetime, penalties, ε и health — явные адаптации; нельзя назвать стенд точной копией всей Finagle.

H1/H2: DAE против no_age, один и тот же config кроме β и label variant. Независимый tuning абляции запрещён. H3: DAE против Peak, full-policy claim без атрибуции age. Prior/floor/decay различия допустимы между полными алгоритмами, но не внутри matched pair.

Обязательные negative fixtures: старый long request при свободных workers; nearly simultaneous completions в обоих порядках; low-rate stale recovery; epoch reset с ещё живым старым token. Age не residual work; score не prediction response time.

## 6. Измерения и экспериментальная матрица

Полный Date.now client call — SLO/errors/H1/H3 с ±1 ms sensitivity. Native k6 Response.timings.duration — success p99 H2, без DNS/connect. Сохранить оба и не писать end-to-end non-inferiority по native результату. T13/T16 обязаны обосновать δ_native; float или ns storage сами по себе не доказательство точности. При gate failure H2=measurement-limited, не заменять на router spans.

Открытый P1 до T19: сейчас δ_native неизвестна и h2_eligible=false. Нельзя делать вывод о5% границе ухудшения H2 до bound относительно matched DAE/no_age pilot p99 по ADR0002/metrics и проверки положительного main denominator. Функциональные k6 fixtures и зарегистрированные длительности этот gate не закрывают.

H1: E05a первые5 s, DAE/no_age; H2: E01α.5 весь measurement, та же пара; H3: E05a первые60 s, DAE/Peak. Полные thresholds/guards и family rules — hypotheses/statistical-analysis. H1 требует pilot sample/timeline gates. Непройденная гипотеза не разрешает сменить окно после данных.

Матрица S1–S7: **468 valid workload runs при n10**, **738 при n20**. Default-only. При default warmup90/drain5/cooldown30 расчётные бюджеты соответственно57.8333/90.5417 h без startup, invalid repeats, pilot/calibration, E10 и reproduction. E10 и T25 считаются отдельно; runner выводит полный план перед запуском. Нет обязательного N2/8 workload sweep и скрытого tuning.

E11 содержит intrinsic SLO violations; E11b — дополнительная смесь без них. Разделить классы offline, не сообщать класс policy. Negative results обязательны к отчёту.

## 7. Качество и тестирование

Типизированные config/outcomes/errors, явные единицы, bounded state, monotonic library clock, no network/disk under lock. Public consumer в отдельном Go-модуле — обязательный тест переиспользуемости.

Проверки: один Pick→один эффективный Complete; invalid/foreign/duplicate lease; Close/drain timeout; old epochs; no healthy; common health; физически одна upstream attempt; cancellation в очереди и worker; P2C distinct candidates/uniform ties; Peak Get/Snapshot различие; matched ablation config diff; diagnostics без RNG side effects; raw completeness; разные timing intervals; whole-block inference и censored outcomes.

Fixtures маркируются synthetic_test_fixture и не используются как research results. Малая functional проверка не доказывает efficiency; broad tests не повторять без новых изменений/ошибок.

## 8. Приёмка задач и документация

Для каждого T-ID выполнить все поля «Приёмка» и «Проверка», приложить evidence, затем закрывать Issue. Текущее фактическое выполнение отражено PROJECT_STATUS и Issues. Общие gates — AC01–AC15, включая public API и measurement precision. Tests/run нельзя объявлять успешными по одному start/toast.

Commit содержит T-ID; docs/config/schema/implementation меняются согласованно. PROJECT_STATUS отражает completed/pending/checked/limits; README содержит runnable команды только после фактической проверки. GitHub Issues зеркалируют tasks.md, без устаревшего бюджетного или baseline текста.

## 9. Архитектурные изменения

Значимое изменение API/state/формулы/outcome требует scoped plan и ADR под docs/adr; обновить канонический документ, tasks, acceptance и handoff. До freeze — новая revision; после freeze — новый experiment ID и сохранение старых raw/config. Не переносить результаты между семантически разными commits. Чужие незакоммиченные изменения не перезаписывать.

## 10. Открытые вопросы

O01 host/resources; O02 вузовские нормы/календарь; O03 pinned версии; O04 C_ref/VU/warmup/n и feasibility H1; O05 backup raw и доступ; O06 закрыт: приватный [Project №5](https://github.com/users/hedw1qqq/projects/5) создан через gh и связан с репозиторием; O07 native timing bound. Эти вопросы не разрешены выдуманными ответами. Ошибка измерителя требует исправления или честного limitation, а не фиктивного прохождения gate.

O08 runtime stop/start: boot generation/correlation реализована по [ADR0014](docs/adr/0014-replica-boot-observation.md); offsets остаются process-local, raw rows разделены boot_id/terminal_sequence, GET/admin/v1/boot readonly. [Evidence](docs/development/t14-boot-verification.md) подтверждает pre-traffic restart и graceful accounting. Active-kill completeness ещё открыта: при missing shutdown хвост неизвестен, отсутствующие physical terminals не синтезируются. До научного E06b выбрать admission/capture evidence либо заранее согласованную endpoint eligibility через отдельный ADR; строгий T15 loss gate не ослаблен. Controller ACK не доказывает physical completion. Пилотные/научные restart runs пока не подтверждены.

## 11. Первая конкретная задача

Актуальная инженерная очередь на 15.10.2026: native/batch identity+verification и immutable per-attempt index. Canonical materializer по [ADR0033](docs/adr/0033-canonical-manifest-seal.md) и multi-domain verifier готовы; [текущие проверки](docs/development/t15-canonical-seal-verification.md) сохраняют ненаблюдавшиеся facts/coverage UNKNOWN и actual outputs UNSEALED. Reuse existing auditors/monotonic origin/source binder; не подставлять block1/HEAD/machine fields ради schema compliance. T15 открыта до полной приёмки; measurement prerequisites готовятся до main по T16/T19. O08 остаётся отдельным научным вопросом forced-kill completeness.

Продолжить **O08: active-kill accounting**, используя готовую boot correlation; сначала scoped plan/ADR для независимого admission/capture evidence или endpoint eligibility, не менять научные условия молча. Native forced-kill fixture уже проверена: client/router error сохранён, physical tail unknown; Docker active kill и независимое admission accounting ещё требуются. Unclosed boot не проходит completeness gate. Затем интегрировать validate/plan/resolve-job, Controller/OwnedDocker/ProducerClock, private bounded listener и streaming ARR_ANCHOR ingestion, Docker producer, initial ACK→warmup→phase barrier→events→drain→collect, resources/repeats/interrupt. Actual source/projection уже проверены с native k6; не считать их precision certification. Не использовать container launch/stdout receipt или replica origin_utc как точный t0 и не восстанавливать monotonic component из JSON UTC. Reuse pins/owned cleanup, отдельно удалять oneoff generator. Раздельно проверить host/producer uncertainty, сохраняя measurement-limited при unknown bound; многосуточная main серия требует отдельного бюджета.

## 12. Завершение ВКР

AC01–AC15, valid artifacts, independent reproduction, public consumer, записка/защита и подтверждённая traceability. Если DAE проигрывает, показать область ограничений и достаточность более простого метода; выбирать итоговую рекомендацию по данным. Самостоятельная реализация и честное сравнение — вклад, универсальная новизна и production readiness не обещаются.
