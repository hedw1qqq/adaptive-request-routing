# Приёмка системы и исследования

| Gate | Условие | Свидетельство | Связанные требования |
|---|---|---|---|
| AC01 Docs | Все предусмотренные файлы, ссылки и термины согласованы | Проверка комплектности и review протокола | NF10 |
| AC02 Config | Неверные schema/keys/ranges rejected до запуска | Negative fixtures, resolved-config test | F01 |
| AC03 Dataplane | Один request→одна попытка, правильные ошибки | End-to-end counts, failure/cancel tests | F02, F05–F06 |
| AC04 Replica | Workers/FIFO/queue cap исполняются | Наблюдаемые queue/service times и cancellation tests | F03, F07 |
| AC05 Policies | A01–A07/variants соответствуют protocol2; Peak pinned, matched no_age | Source-trace/cold/idle/Get/Snapshot tests, β-only config diff, negative fixtures | F04 |
| AC06 Concurrency | Нет race, double complete, отрицательных n | Race/stress и after-drain reconciliation | NF01, NF04 |
| AC07 Observation | Raw complete, boot domains разделены, bounded labels, CPU/queue видимы; HTTP status/code согласованы | Два interval_name, native precision evidence, raw/age counts, observer invariance; mismatched HTTP и boot/sequence/loss negatives; missing shutdown=unknown tail | F09, NF03 |
| AC08 Runner | Strict config/canonical jobs, initial ACK до warmup; actual producer origin и confirmed/unknown/not attempted events различимы; interrupted/invalid runs не теряются | Config/job negatives, matched DAE/no_age, parallel targets, ACK echo/timeout/cancel/recorder/ledger; owned process faults; source marker/probe ownership и conditional projection не заменяют accuracy bound; phase barrier, lifecycle, manifest/checksum audit | F10, NF11 |
| AC09 Calibration | Generator/router/replicas измерены отдельно | Curves, VU/rate validation, C_ref definition | NF05 |
| AC10 Protocol | Default-only, precision, H1/H2/H3 windows, n/phases/E09 rates frozen с provenance | Frozen commit/tag и preregistration record; registered planner rejects mismatch, проверяет pilot source hashes | F12 |
| AC11 Study | Матрица S1–S7 и E10 protocol2 выполнена либо отклонение заранее согласовано | Run index, invalid log, coverage matrix | F11, NF09 |
| AC12 Statistics | H1/H2 DAE/no_age, H3 DAE/Peak; правильные intervals/windows, guards, block CI | Fixtures, analysis review, effect tables | NF12 |
| AC13 Reproduction | Другой clean checkout восстанавливает analysis и выбранные runs | Reproduction report и hashes | F13, NF02 |
| AC15 Library | Внешний consumer импортирует routing без internal; lifecycle безопасен | Foreign/duplicate/invalid/Close/race tests и clean consumer reproduction | F15 |
| AC14 Thesis | Выводы следуют из данных, ограничения включены | Traceability claim→figure→artifact | NF10 |

Для AC02/AC08 сервисы должны исполнять exact saved normalized config по ADR0020: explicit policy/health/workload/observation/seeds/limits и actual GOMAXPROCS, без scientific CLI overrides; startup diagnostic/hash сравниваются с ожидаемой projection. Fail-before-artifacts negatives и compiled service/raw audit обязательны. Diagnostic не подтверждает cpu/memory enforcement или scientific seal — эти доказательства проверяются отдельно creator/collector.

Фактическое выполнение инженерных задач отражает PROJECT_STATUS.md; эта таблица задаёт полные gates системы и исследования, не объявляет их закрытыми. Дополнительные gate-specific условия и способы проверки указаны в каждой T-задаче. Budget plan с нулевыми фазами не проходит AC10; registered planner проверяет только параметры/происхождение файлов, все научные и budget prerequisites проверяются отдельно.

AC07/AC08 для supplementary resources: ADR0031 требует exact owned daemon/container/image/generation binding, raw→typed→paired sample audit, bounded cancellation/join до hashing и явные unavailable reasons. Cgroup CPU/memory generator/auxiliary не смешиваются с app-process RSS; подмена memory usage→RSS отклоняется даже при правильном SHA. Own generator start/completion races не создают измерения и retries, foreign generation/auxiliary stop остаются ошибкой. Engine stream consistency не закрывает full runtime/resource interval coverage, precision или scientific eligibility; для них нужны отдельные gates по runtime-evidence-plan.

ADR0032 задаёт проверку AC07/AC08/AC13 между config/spec/settings/startup/app/engine/environment domains, включая server API и inner/outer monotonic duration containment. Sampling coverage требует producer-clock-origin + conditional envelope, brackets, worst-case gaps и отдельные generation domains. Legacy origin не восстанавливается вычитанием wall UTC. Missing facts/gaps → unknown; contradictions → fail даже при пересчитанных hashes. Наличие реализованного verifier не означает прохождение gates на конкретной машине.

AC08/AC13 canonical materialization по ADR0033: mandatory unknown не заполняются defaults; unsealed не имеет manifest.json/payload. Ready payload hashes находятся в manifest, manifest hash — только в checksum list, checksum не хеширует себя. Source/raw неизменяемы, существующий destination не перезаписывается. Storage-only verify не научный seal; malformed optional capture сохраняется unsealed, copy IO failure не оставляет descriptors/staging. Native/batch identity и per-attempt index остаются отдельными обязательными условиями T15.

AC08 native offline verification по ADR0034: closed receipt dispatch/layout, config/admin/boot/raw/summary/clock checks и сохранение aborted partial данных обязательны. Client stream создаётся лениво; count0 без файла сверяется с raw, count>0 без файла — FAIL. Source/runtime/physical/precision UNKNOWN не повышаются по completed receipt или boot endpoint. Общий batch ledger/canonical identity/per-attempt index ещё обязательны; native audit сам по себе не закрывает T15.

AC08 batch index по ADR0034 реализован: обе попытки/все slots, full-block repeat без mixing, fatal/cancel без external exclusion, отдельные reports и source inventory hash обязательны. Malformed child receipt/late ledger failure не удаляют остальные разобранные runs. Frozen plan binding не attestation; index checksum не science. ADR0035 добавляет exact prepared inputs и fresh batch→canonical projection: budget/SHA до dispatch, identity только из проверенного join, source guards после staging verification/fsync, legacy unknown остаются null. Для полной T15 ещё independent compiler/registration provenance и прочие prerequisites; unsealed не scientific pass.

Блокирующие дефекты: скрытые retries, подмена неотправленного запроса успешным, потеря events, смешение training/main, алгоритм с доступом к fault ground truth, неверная единица latency. Косметические недостатки dashboards не равны провалу научной части, но фиксируются в handoff.

AC08 E09 reference integrity: supplied root должен независимо подтверждать exact selection и каждый declared input в bounded safe scope; missing historical evidence UNKNOWN, contradiction и изменение между чтением/публикацией FAIL. Не терять остальные batch reports из-за external evidence failure. Integrity PASS не pilot-quality/selection-validity/compiler proof; T16/T19 должны подтвердить соответствующие prerequisites отдельно. [План/граница](../architecture/plan-provenance-plan.md).

AC08 compiler replay: pure bulk step должен воспроизводить full plan/schedule и все явно запрошенные assigned identities, включая две попытки и canceled zero-dispatch без придуманных runs; drift/foreign registration/invalid requests rejected до результата. Сильная проверка source provenance требует отдельного committed-source/locked-compiler bridge и late source guards; успешный pure CLI не повышает scientific eligibility. [ADR0036](../adr/0036-bulk-compiler-replay.md).

До AC10: H1≥1000 отправок за5s в pilot, uncertainty actual fault interval≤10ms с учётом anchor error; nullable неизвестный bound не проходит gate. Native H2 bound проходит metrics gate с evidence. Если нет — не запускать зависимое confirmatory сравнение, не ослаблять критерий после main. E11 intrinsic floor и E11b обязательны к интерпретации. Документационная проверка не подтверждает эти будущие измерительные gates.
