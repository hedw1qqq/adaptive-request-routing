# Воспроизводимость и форматы артефактов

**Область:** ниже сохранён protocol 2. Для новой темы предложено [P2-HTTP-1](http-router-amendment-v2.md) по [ADR0069](../adr/0069-http-router-study-revision.md): другой будущий объём, инженерный G1 и обязательные независимые C-age/C-Peak, ещё без runtime/freeze. Старые H1–H5, численные правила и зарегистрированные/raw артефакты не переименовываются. Новый план не исполняется существующим CLI автоматически.

Offline audit использует неизменяемые schema inputs на время процесса: reference registry и bounded parsed-schema cache(64entries) переиспользуются, каждое событие всё равно валидируется полностью. После изменения schema files запускать новый audit process; hot reload не поддерживается. Это не кэш результатов и не отмена source/hash guards. [Измерение I/O и regression evidence](../development/t15-validator-performance-verification.md).

## Локальное хранение — решение автора22.10.2026

Functional проверки и ограниченный T16 pilot выполняются на текущем ПК Windows/WSL/Docker Desktop. Данные сохранять в `experiment-data/` (правило `.gitignore`), подкаталоги functional/calibration/pilot/analysis/builds/archives/manifests. Новые runs получают свежие каталоги; raw не редактировать, исходные failed/aborted attempts сохранять. Run receipts/manifest/checksums создаются существующим pipeline; `scripts.artifact_retention archive/verify/restore` — для owned receipt trees. Старые функциональные fixtures без execution receipt имеют отдельный file inventory, не execution seal; receipt ради архива не выдумывать.

На22.10 сохранены9functional raw trees, catalog-20261022.json, manifests/, SHA256SUMS-20261022 (394files snapshot) и два analysis reports; исходные tmp trees оставлены. Checksums и colocated ZIP защищают проверяемость локальной копии, но это **не независимый backup**, не scientific validity. T15 independent-backup requirement остаётся невыполненным. По разрешению автора оно не блокирует functional/limited pilot; перед main отдельно оценить storage budget и резервирование. Внешнюю backup инфраструктуру не создавать. Более ранние требования об external archive ниже применяются к полной приёмке/main и не отменяют это разрешение ограниченных локальных работ.

## Единица воспроизведения

Один run = конкретный commit + resolved config + machine/environment + seeds + image digests + timeline + raw outputs. Воспроизводимость означает повторение процедуры и статистически сопоставимых эффектов, а не идентичный порядок concurrent событий.

Executable `experiment` поддерживает validate, plan, resolve, resolve-job, batch-plan, run-native, run-compose и run-batch; сбор raw встроен в coordinator. Offline verification — scripts.verify_run/batch_verification/canonical_manifest/artifact_retention. Отдельный analyze pipeline ещё T17. Точные flags и проверенные примеры — в development docs; проектируемые операции не считать существующими автоматически.

Batch index по ADR0034 хранится отдельно от неизменяемого raw: batch-index.json/checksums.sha256 и optional exact frozen-plan.json. Он содержит обе разрешённые попытки каждого блока/все slots, включая invalid/aborted/unstarted, и отдельные per-run reports. Input inventory hash связывает index с raw; source/registration/precision proof независим. При диагностическом structural inventory receipt_identity=null; payload/receipt errors проверяются по одному, не удаляя остальные runs. Index storage verify не научная аттестация. [Команды и actual evidence](../development/t15-batch-verification.md).

## Каталог одного прогона

`results/raw/<experiment_id>/<run_id>/` содержит:

| Файл | Обязательные поля / содержание |
|---|---|
| manifest.json | schema_version, protocol_version=2, algorithm, variant, run_id, status, commit, dirty, config_sha256, seeds, versions, images, environment, phase bounds, exclusions, artifact sha256 |
| resolved-config.yaml | Все эффективные значения, без секретов и неявных defaults |
| client-events.jsonl | schema_version, run_id, request_id, work_index, work_class, send_offset_ns, terminal_offset_ns, duration_ns (=full_call_duration_ns), full_call_duration_ns, native_http_duration_ms nullable, native_http_duration_ns nullable, timing_null_reason nullable, timings.blocked/connecting/tls_handshaking, status nullable, outcome, error_code nullable, replica_id nullable |
| router-events.jsonl | request_id, reserve/terminal offsets, token_id nullable, replica_id nullable, epoch, selected_reason (policy/explore/reject), n_before, score nullable, decision_wait_ns, decision_compute_ns, feedback_duration_ns, upstream_duration_ns nullable, attempted, outcome, penalty_sample_ns nullable, estimator_eligible, age_active, age_changes_winner |
| policy-traces.jsonl | Отдельный observation-seed sample 1%: request_id, pair IDs, n_before, ages, estimator state, actual/hypothetical scores и winners; exact fields по metrics; фиксировать число sampled/lost |
| replica-events.jsonl | request_id, replica_id, boot_id, terminal_sequence, admit/start/end offsets относительно данного boot, queue_duration_ns, service_duration_ns, captured_multiplier, work_class, outcome; поля непройденных стадий null |
| replica-lifecycle.jsonl | Раздельно извлечённые immutable boot/shutdown markers: run/replica/boot IDs, origin_utc, offset_ns, terminal_count, dropped/write_errors; исходный mixed stdout также сохраняется |
| timeline.jsonl | Phase/action/origin, event/target/planned_offset, attempted, nullable sent/ack/actual bounds/anchor uncertainty/server reports/failure; [ADR0011](../adr/0011-control-timeline.md), strict timeline schema1 |
| generator-summary.json | P/A/C, dropped_iterations, iterations, VU settings, achieved rates, k6 version |
| resource-samples.jsonl | UTC/offset, component, CPU seconds, RSS bytes, throttling, host load; unavailable counters null |
| producer-clock-origin.json | Monotonic launch offset относительно receipt start, identity UTC/run; legacy отсутствие не backfill |
| engine-collection.json / engine-probes.jsonl / engine-resource-samples.jsonl / engine-summary.json | Owned supplementary cgroup domain, immutable identities, raw/paired values, offsets/skips/unavailable reasons; cgroup memory не RSS |
| logs/ | stderr/stdout и lifecycle errors, sans secrets |
| checksums.sha256 | SHA-256 всех immutable артефактов, кроме самого checksum file и поля manifest, вызывающего самоссылку |

Правило хешей: manifest перечисляет hashes payload-файлов; checksums.sha256 включает их и окончательный manifest. Сам checksums не хешируется в manifest. После seal любые изменения создают новый artifact set/version; raw не правится для очистки.

Replica boot domains проверяются по [ADR0014](../adr/0014-replica-boot-observation.md): новый runtime требует boot_id/terminal_sequence в каждом physical terminal и matching startup marker. Historical schema1 rows без пары остаются читаемыми как legacy, но не годятся для нового multi-boot accounting. Для graceful boot закрывающий count подтверждается unique sequence1..count, origin/offset ordering и zero writer losses; порядок concurrent terminal rows не обязан совпадать с sequence. При отсутствии shutdown tail_loss_count и missing_terminal_count неизвестны, physical_complete=false. Client/router error не заменяет отсутствующее physical событие; строгий T15 completeness gate не ослаблен. Scientific E06b eligibility до отдельного решения O08 не подтверждена.

## Требования к сериализации

UTF-8, JSONL одна запись на строку, целочисленные nanoseconds, конечные JSON numbers (NaN/Inf запрещены), explicit null. Manifest содержит clock source и resolution для каждого интервала, native_error_bound_ns и precision_evidence, а также fault timing uncertainty; единицы хранения не приписывают прибору ложную точность. Для k6 сохраняется original stdout как дополнительный payload artifact, затем проверяется однозначное выделение JSON событий runner. Сжатие gzip после закрытия допустимо; checksum относится к реально сохранённым bytes. Все таблицы производных данных CSV UTF-8 с header, decimal point и описанием единиц; analysis-summary.json сохраняет protocol_version, contrast/interval/window, estimator, CI method, seeds, input hashes, nominal/conservative решения H1–H3 и measurement-limited reason. Изображения SVG/PDF, для записки дополнительно PNG при необходимости.

request_id уникален во всём run, например строковая композиция run_id и global work_index; duplicate IDs invalid. При фазах/сценариях индекс не должен повторяться. Ошибка до router admission остаётся в client file, без фиктивного router token. Router reject имеет отдельное событие без upstream attempt. Обязательная reconciliation:

- A=C на клиенте после drain.
- router admitted = sum reservations; каждая reservation имеет один terminal.
- attempts≤reservations и равно числу attempted=true; successes не превышают attempts.
- Конечный router inflight=0; все replica очереди и workers освобождены после drain/cleanup.
- Исключения transport-before-router/response-loss документируются при сопоставлении client и router counts; не требовать невозможного абсолютного равенства разных уровней.

## Окружение

Записывать OS/kernel, CPU model/count, RAM, power plan, architecture, virtualization/WSL2, Docker/Compose, Go/k6/Python и зависимостей, GOMAXPROCS, image digest, cpu/memory limits, network mode, endpoints, versions git и analysis. Секреты, access tokens и персональные headers не входят в manifest.

Source of truth: raw клиентские события для качества, resource samples для стоимости, config/timeline для treatment. Prometheus retention и Grafana screenshot не заменяют архив. Для полного переноса сохранить scrape export/TSDB snapshot при возможности, но primary metrics должны восстанавливаться без Grafana.

## Хранение и повторный запуск

Для source-bound plan reproduction сохранять build/runner proofs, committed snapshot/repo commit, SDK identity и отдельный fresh compiler capture; batch index не переносит эти большие зависимости автоматически. [ADR0037](../adr/0037-source-bound-compiler-audit.md), [команды](../development/t15-source-compiler-verification.md). При восстановлении заново выполнить fresh audit с новыми output directories; совпадение storage checksums старого index не заменяет source/registration/runtime/precision revalidation. Локальные proof SHA из functional evidence не подставлять в новые runs.

E09 referenced files повторно хешируются через explicit --registration-evidence-root, отдельный integrity-only gate и относительный inventory. Root/refs сохранять в том же приватном evidence backup; canonical/index не копируют большие external files автоматически. Integrity hashes не доказывают качество pilot или научную обоснованность выбора rates. [Команды/проверки](../development/t15-registration-reference-verification.md).

Новые canonical batches сохраняют exact prepared plan/templates/registration metadata по [ADR0035](../adr/0035-prepared-inputs-and-batch-manifests.md). При offline replay проверять snapshot SHA/size и receipt до join, не восстанавливать Go JSON hashes сериализацией Python. `seal-batch` получает job через fresh audit, cached index не доказательство. Legacy missing snapshot → unknown, не synthetic восстановление. Metadata agreement отдельно от independent compiler reproduction и referenced pilot raw validation. Source guards index/envelope выполняются после staging verification/fsync; raw во время audit должны быть завершены и неизменны. Команды и фактические границы — [T15 evidence](../development/t15-prepared-inputs-verification.md).

В Git хранятся docs, configs, схемы, маленькие проверочные fixtures, summary manifests, preregistration и финальный отчёт. Большие `results/raw/`, бинарные файлы и локальный TSDB игнорируются. Перед исследованием T15 выбирает отдельное резервируемое хранилище; приватный доступ и checksum index обязательны. Не полагаться только на временный CI artifact retention.

Другой исполнитель клонирует закреплённый commit, восстанавливает образы по digests, проверяет конфигурацию и machine profile, выполняет plan, затем runs и analysis, сверяет counts/hashes и эффект с CI. Если hardware отличается, сначала собственная calibration; такие runs образуют отдельную population. Приватный репозиторий доступен руководителю только после выдачи ему прав владельцем.

## Local SDK source verification — 24.10.2026

[ADR0059 evidence](../development/t16-sdk-source-binding-verification.md) связывает single Compose SDK run с committed app/runner и shared binary+original descriptor. Оператор передаёт app proof roots и SDK rebuild/source/dependency roots явно; source commit должен быть доступен в Git. Raw references не разрешают чтение arbitrary host paths. WSL verifier использует Python3.12.1 с requirements/schema.lock; Linux snapshot host modes не переинтерпретируются Windows-проверкой.

На текущем /mnt/c Linux renameat2(RENAME_NOREPLACE) вернул EINVAL. Canonical envelope создаётся на native Linux FS, проверяется, затем переносится с exact hashes через Windows no-replace publication в локальный experiment-data. Не заменять это обычным overwrite-capable Linux rename. Actual envelope остался UNSEALED: resource/precision/runtime UNKNOWN сохранены.

Решение автора: functional/calibration/limited pilot данные пока хранятся только локально с manifests/SHA-256, вне Git. Independent backup T15 не выполнен и не блокирует независимые инженерные задачи. До main series отдельно оценить объём/backup и согласовать бюджет; remote backup infrastructure сейчас не создаётся.

Перед полноценными локальными измерениями производительности заранее предупредить автора о необходимости закрыть игры, запись/стриминг и приостановить загрузки в лаунчерах. Приложения автора автоматически не закрывать. Готовность ПК уточнять перед серией; заявление автора о свободном ПК и фактические resource observations сохранять раздельно. Такая готовность сама по себе не доказывает host isolation. Обычные functional/CI/lifecycle checks не требуют закрытия игр. Historical runs без этих сведений сохраняют unknown фон, их не объявлять задним числом выполненными в quiet-host условиях.
