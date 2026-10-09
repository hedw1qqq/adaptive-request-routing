# Задачи реализации и исследования

Статус всех T01–T28: **не начато** на момент передачи. Это будущая работа, не результаты текущего документационного этапа. GitHub Issues зеркалируют эти спецификации; ссылки находятся в [github-tracking.md](github-tracking.md).

P0 — блокирует достоверный результат; P1 — обязательная завершающая/расширенная часть. Сложность S≈0.5–1, M≈1–3, L≈3–6 рабочих дней автора с проверкой; это плановая оценка, не обещание скорости ИИ. Машинное время экспериментов учитывается отдельно.

## T01 — Согласовать scope, оборудование и правила ВКР

- **Описание:** подтвердить stateless-смысл реплик, экспериментальный вклад, доступный Linux/WSL2 host, календарь и требования кафедры.
- **Цель:** устранить внешние ограничения до реализации.
- **Предусловия:** прочитаны research и technical-specification; доступен автор ВКР.
- **Зависимости:** нет.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** запись решений O01/O02 и hardware inventory в docs; вопросы без ответа явно остаются открытыми.
- **Приёмка:** scope не расширен молча; host/resources и ограничения известны; университетские требования подтверждены документом либо помечены неизвестными.
- **Проверка:** review автора, сверка inventory с фактической средой.

## T02 — Закрепить схемы v1 и версии инструментов

- **Описание:** выбрать совместимые версии Go, k6, Compose, Prometheus/Grafana/Python; создать schemas config, HTTP и artifact records по interfaces.
- **Цель:** сделать контракты проверяемыми до сервисов.
- **Предусловия:** известен целевой OS/architecture.
- **Зависимости:** T01.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** schemas, version lock, примеры валидных и ошибочных документов, документация units.
- **Приёмка:** unknown fields/ranges/дубли отклоняются; resolved config содержит defaults; версии не `latest`; все поля raw и manifest представлены.
- **Проверка:** schema fixtures и review соответствия Markdown.

## T03 — Создать Go-каркас и базовую CI

- **Описание:** создать module, CLI entry points router/replica/experiment, каталоги и pinned build environments.
- **Цель:** единый путь сборки и проверки будущего кода.
- **Предусловия:** T02 contracts готовы; код ещё не считается работающим стендом.
- **Зависимости:** T02.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** Go module, build/test CI, минимальные CLI help и конфиг-валидация.
- **Приёмка:** clean clone собирается; format/vet/unit checks проходят; CI не запускает научные benchmarks на shared runner.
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
- **Зависимости:** T03, T04.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** router HTTP flow, bounded body/payload, cancellation propagation, attempt counter.
- **Приёмка:** success/502/503/504 и invalid response различимы; POST физически не повторяется при reused-connection failure; upstream освобождается при cancel.
- **Проверка:** fake upstream integration tests, disconnect/read-error cases и подсчёт реально принятых запросов.

## T06 — Реализовать общий reservation/accounting

- **Описание:** атомарные SelectAndReserve/Complete, tokens/epochs, n_i, oldest pending, bounded global admission.
- **Цель:** убрать concurrency-искажения сравнения.
- **Предусловия:** lifecycle T05 определён.
- **Зависимости:** T05.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** shared state/healthy pool, двусвязный pending list, invariants, decision spans.
- **Приёмка:** n неотрицательны; одна reservation→один terminal; removal O(1); cap=4096; complete освобождает и при failed send.
- **Проверка:** race/stress/random interleaving tests; fake clock; after-drain counters=0; duplicate completion выявляется.

## T07 — Реализовать общий health manager

- **Описание:** UP/DOWN, independent active/passive streaks, cooldown, epochs, reset estimator hooks.
- **Цель:** одинаковая обработка недоступности всех алгоритмов.
- **Предусловия:** accounting умеет epochs, replica readiness реализован.
- **Зависимости:** T04, T06.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** probes и state transitions, no_healthy rejection, health events.
- **Приёмка:** 3 failure/2 recovery probes и 2 s cooldown соблюдаются; queue_full не eject; old epoch не обновляет новое состояние; probes не workload.
- **Проверка:** fake clock timelines, all-down, restart и late completion integration cases.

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

- **Описание:** точные A05/A06, penalty samples, cold/reset, idle decay и общий exploration wrapper.
- **Цель:** честное сравнение с latency-aware методами.
- **Предусловия:** fake monotonic clock и accounting доступны.
- **Зависимости:** T09.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** estimators, config validation, score snapshots, formula tests.
- **Приёмка:** вычисления совпадают с ручными примерами в пределах float tolerance; client cancel не обучает; error penalty=D; ε одинаков.
- **Проверка:** step/idle/outlier/m=1/old-epoch tests, no NaN и negative duration.

## T11 — Реализовать DAE и его абляции

- **Описание:** A07, max двух EWMAs и β·oldest pending, no-age/single/no-explore configs.
- **Цель:** реализовать исследуемую модификацию без лишних источников информации.
- **Предусловия:** baselines A05/A06 проверены.
- **Зависимости:** T10.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** DAE, ablation profiles, negative examples.
- **Приёмка:** β=0 устраняет age; τ_s=τ_f даёт равные estimators; долгий pending влияет до completion; policy не читает work_class/timeline/server queue.
- **Проверка:** synthetic state tests с fake clock, анализ зависимостей и comparison traces.

## T12 — Реализовать наблюдаемость

- **Описание:** metrics, async events, resource counters и Grafana panels по metrics.md.
- **Цель:** видеть влияние policy и причину отклонения.
- **Предусловия:** router/replica lifecycle стабилен.
- **Зависимости:** T06, T07.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** metrics registry, bounded labels/buffer, Compose monitoring, dashboard definitions.
- **Приёмка:** request_id не label; потеря events counted; scrape не меняет scores/PRNG; latency units согласованы.
- **Проверка:** known-count fixture, buffer overflow test, dashboard smoke, metrics-cardinality review.

## T13 — Реализовать открытый генератор нагрузки

- **Описание:** k6 arrival stages, global work_index, class sequence, client events и dropped iterations.
- **Цель:** отделить внешнюю λ от скорости ответов.
- **Предусловия:** закреплена версия k6 и HTTP contract.
- **Зависимости:** T02, T05.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** load scenarios, JSON terminal events через stdout/runner, index/seed validation и plan generator; clock source/resolution в manifest.
- **Приёмка:** одна iteration→один HTTP request; retries/sleep отсутствуют; IDs не повторяются; client duration включает всю HTTP call; losses/drops видимы; Date.now() не выдаётся за наносекундную точность.
- **Проверка:** fast endpoint rate test, timeout saturation, class determinism across VU schedules.

## T14 — Реализовать runner и fault timeline

- **Описание:** validate/plan/run/collect, Compose project isolation, warmup/barrier/events/drain/cleanup.
- **Цель:** автоматизировать воспроизводимую процедуру без ручного вмешательства.
- **Предусловия:** k6, admin API и контейнеры доступны.
- **Зависимости:** T04, T07, T12, T13.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** Go runner, configs E01–E11, order schedule, lifecycle logs, wall/monotonic clock monitoring на измерительных хостах.
- **Приёмка:** plan выдаёт exact cells/seeds/runtime; event ack записан; interruption сохраняет run; cleanup не трогает чужие контейнеры.
- **Проверка:** dry-run, deliberately failed startup/admin action, остановка и повтор с новым run_id.

## T15 — Реализовать артефакты и архивирование

- **Описание:** manifest/checksum seal, event validation/reconciliation и external storage index.
- **Цель:** исключить невосстановимые или неполные результаты.
- **Предусловия:** определено резервируемое приватное хранилище raw.
- **Зависимости:** T12, T14.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** artifact schemas/verification, immutable run index, retention procedure.
- **Приёмка:** все raw files имеют hashes; нет hash recursion; mismatch/loss/duplicates invalid; большие raw не попадают в Git; restore проверен.
- **Проверка:** повреждение тестового файла, missing events, round-trip archive/restore, secret scan.

## T16 — Откалибровать компоненты и провести пилот

- **Описание:** separate replica/router/generator curves, VU и warmup selection, tuning по fixed budget.
- **Цель:** выбрать реализуемый диапазон и план точности до main data.
- **Предусловия:** исправен end-to-end stack и validator.
- **Зависимости:** T11, T15, T18.
- **Приоритет / сложность:** P0 / L плюс машинное время.
- **Изменения:** pilot artifacts, C_ref profile, resource limits, chosen n/durations, tuning log.
- **Приёмка:** C_ref независимо от tested policy; нет generator bottleneck на planned range; tuning одинакового бюджета; все candidates сохранены.
- **Проверка:** review capacity curves, rate/drop audit, audit seed separation и rules.

## T17 — Реализовать проверяемую аналитику

- **Описание:** cohorts, quantiles, paired bootstrap, adaptation/censoring и figures из raw.
- **Цель:** получать выводы воспроизводимо и без ручных исправлений.
- **Предусловия:** схемы и тестовые fixtures известны; реальные результаты для разработки не нужны.
- **Зависимости:** T02, T15.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** analysis package/lock, CLI, tests, V01–V12 generation.
- **Приёмка:** nearest-rank корректен; ошибки не исчезают; CI resamples whole blocks; clock-resolution sensitivity и консервативные confirmatory bounds применены; одинаковые inputs/seed дают одинаковые aggregate files.
- **Проверка:** вручную рассчитанные fixtures, all-errors/empty-tail/censored fixtures, independent review формул.

## T18 — Проверить интеграцию и изоляцию эксперимента

- **Описание:** короткие functional runs для всех policies, faults/cancel/all-down, dependency boundary audit.
- **Цель:** устранить ошибки стенда до пилотных измерений.
- **Предусловия:** политики, runner и artifact verification готовы.
- **Зависимости:** T11, T15.
- **Приоритет / сложность:** P0 / M.
- **Изменения:** E2E tests и validation report, список устранённых дефектов.
- **Приёмка:** нет retries, race, missing events; health общий; resource limits действуют; policy не знает injected state.
- **Проверка:** AC02–AC08, race/stress, известные fault timelines; тестовые цифры не помечать research results.

## T19 — Заморозить основной протокол

- **Описание:** закрепить tuned/default profile, n, durations, primary contrasts, seeds, rules и runtime budget.
- **Цель:** предотвратить подгонку исследования после данных.
- **Предусловия:** pilot и аналитика приняты; hardware calendar доступен.
- **Зависимости:** T16, T17.
- **Приоритет / сложность:** P0 / S.
- **Изменения:** preregistration document, frozen configs и git tag; experiment_id.
- **Приёмка:** все O04 решения закрыты; planned matrix machine-readable; основной H1/H2/H3 анализ воспроизводим из записи.
- **Проверка:** независимый review автора; timestamp/tag предшествует первому main run.

## T20 — Выполнить основную сравнительную серию

- **Описание:** E01–E09, все A01–A07, registered blocks/order и invalid handling.
- **Цель:** получить полный набор сравнительных данных.
- **Предусловия:** frozen protocol и свободные ресурсы.
- **Зависимости:** T19.
- **Приоритет / сложность:** P0 / L плюс около 156 h исходного плана.
- **Изменения:** raw archive, manifests, valid/invalid index, coverage matrix.
- **Приёмка:** каждая registered cell покрыта; configs не менялись; invalid runs сохранены с причинами; backup checksum проверен.
- **Проверка:** runner verify, coverage audit, sample raw reconciliation, отсутствие пропущенных неудачных cells.

## T21 — Выполнить абляции и негативный контроль

- **Описание:** DAE ablations, matching ε baselines, E11 смесь длинных/коротких запросов.
- **Цель:** проверить вклад механизмов и возможный вред age.
- **Предусловия:** configs заранее включены в protocol.
- **Зависимости:** T19, T20.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** ablation artifacts, V09 и negative-case tables.
- **Приёмка:** изменяется ровно обозначенный механизм; те же seeds; class mean и mix совпадают у методов; отрицательные эффекты сохранены.
- **Проверка:** config diff audit, class counts, paired analysis.

## T22 — Измерить накладные расходы

- **Описание:** E10 microbench, fast HTTP, observer-effect и lean accounting baseline.
- **Цель:** отделить selection cost, instrumentation и proxy transport.
- **Предусловия:** workload/state fixed; CPU pinning доступен либо ограничение записано.
- **Зависимости:** T19.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** benchmark artifacts, profiles, allocations, CPU/request и lock wait figures.
- **Приёмка:** N/concurrency matrix покрыта; per-request lifecycle включает Complete; нет вычитания несвязанных p99; абсолютные units и CI опубликованы.
- **Проверка:** profiling review, instrumented/noninstrumented paired runs и benchmark setup audit.

## T23 — Проверить CPU-профиль и чувствительность

- **Описание:** обязательные CPU и N=2/8 серии, отдельные calibration/normalization.
- **Цель:** оценить пределы переноса результатов timer-модели.
- **Предусловия:** sensitivity plan frozen, ресурсы достаточны.
- **Зависимости:** T19, T20.
- **Приоритет / сложность:** P1 / L плюс машинное время.
- **Изменения:** independent profiles/data, comparison tables и validity discussion.
- **Приёмка:** CPU work фиксирован в операциях; hardware differences отмечены; выводы по N учитывают долю degraded nodes.
- **Проверка:** output checksum CPU workload, resource traces, separate analysis populations.

## T24 — Сформулировать результаты и ограниченные выводы

- **Описание:** H1–H5, guardrails, trade-offs, validity и сопоставление с prior art.
- **Цель:** превратить данные в защищаемый исследовательский результат.
- **Предусловия:** main/ablation/overhead/sensitivity завершены и проверены.
- **Зависимости:** T20, T21, T22, T23.
- **Приоритет / сложность:** P0 / L.
- **Изменения:** results report, effect tables/figures, hypothesis verdicts и limitations.
- **Приёмка:** каждая цифра воспроизводится из artifacts; CI и failures указаны; непроверенная новизна/production claims отсутствуют.
- **Проверка:** claim-to-artifact traceability и review научного руководителя по возможности.

## T25 — Независимо воспроизвести процедуру

- **Описание:** чистый checkout, восстановление artifacts, полный rerun analysis и выбранных сценариев.
- **Цель:** проверить переносимость инструкции и качество evidence.
- **Предусловия:** frozen analysis и доступ к архиву.
- **Зависимости:** T24.
- **Приоритет / сложность:** P0 / M плюс машинное время.
- **Изменения:** reproduction report с окружением, командами, hashes и расхождениями.
- **Приёмка:** все figures regenerated; E01/E05a/E07 повторены для P2C-LIF/Peak/DAE; расхождения объяснены, не скрыты.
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
- **Приёмка:** AC01–AC14 выполнены либо допустимые отклонения явно согласованы; нет missing artifacts/secrets; права доступа проверены.
- **Проверка:** clean clone, checksums, repository visibility, final checklist и backup restore.
