# Аудит ВКР после изменения темы — 04.11.2026

**Исторический аудит04.11.** Последующий критический пересмотр и актуальный план — [ADR0069](../adr/0069-http-router-study-revision.md) и [редакция2](../experiments/http-router-amendment-v2.md). Ниже сохранены исходные предложения и область тогдашней проверки.

**Вывод:** инженерное ядро содержательно достаточно для новой темы: библиотека, HTTP-адаптер, семь стратегий, общий lifecycle/health, replica simulator, runner и raw analysis существуют. ВКР ещё не готова к защите: нет завершённой новой зарегистрированной проверки цели против RR, новых freeze/long-job сценариев, окончательной записки и подтверждённых вузовских требований. Это инженерная оценка объёма, не официальная приёмка кафедрой.

Аудит основан на коде `31fc925`, current docs/tests и истории Git. В исходном рабочем дереве оставлены нетронутыми modified `internal/eventlog/writer.go`, `internal/observability/recorder.go` и untracked `cmd/e10http`, `internal/e10http`, `internal/eventlog/flush_test.go`, `docs/adr/0067-fast-http-fixture.md`, `docs/presentations`. Документационная ветка создана отдельно от этого дерева, на том же committed source. Fetch показал main `275bcae` и отдельную forensic ветку `e2064df`; она не слита и не импортирована в эту поставку.

## А. Проблемы, важность и исправления

P1 — меняет смысл итогового вывода или блокирует соответствующий эксперимент; P2 — вводит читателя в заблуждение/раздувает scope; P3 — редакционное. Это приоритеты аудита, не severity production incidents.

| ID | Важность | Файл / наблюдение до ревизии | Исправление / остаток |
|---|---|---|---|
| A01 | P1 | README, research/problem-statement, thesis/objectives, HANDOFF: старая тема; цель — полезность DAE | Новая тема и дословная цель; инженерные задачи; отдельный G1 |
| A02 | P1 | hypotheses, scenarios: H1/H2 age, H3 Peak; RR только3 ориентира | P2-HTTP-1 с заранее выбранным P2C-LIF/RR, B60s,n10, effect/guards; старые H не переписаны |
| A03 | P2 | contribution, introduction, technical-specification, chapters/results/DoD: «реализации нет», future code/configs | Разделены реализованный код, проверки и ещё отсутствующие main results |
| A04 | P1 | replica/pool.go worker + workload.go Execute: multiplier читается при старте, running timer не paused; admin-state.schema.json без freeze | C требует отдельного service gate, versioned research control и race/cancel tests; пока план |
| A05 | P1 | workload.Class(seed,index) общий всем; E11 смесь на всех узлах плюс общий ×5 | D/E не равны E11; новый potential-exposure schedule и replica4-only long operation, без скрытой смены work_class |
| A06 | P2 | S1–S7 468/738 + E10/CPU/reproduction обязательны; results-checklist обещает весь E01–E11 | Разделение minimum98 и deferred; historical obligations сохраняются для полного protocol2 |
| A07 | P1 | PROJECT_STATUS/metrics: C_ref/precision/scientific gates не подтверждены | Gates сохранены, H2 claim отложен; G1 full-call/event validation всё ещё необходима |
| A08 | P2 | metrics: host binding «ещё не реализован», README: batch «ещё T14», V08 lean «unavailable» после поздних checkpoints | Исправлены актуальные описания; хронология evidence не переписана |
| A09 | P2 | public-api Lease row говорит только ReplicaID, но код также имеет Decision; NF07 упоминает registry | Описаны оба read-only доступа и фактический enum/switch extension; external plugin API не обещается |
| A10 | P1 | analysis/bootstrap.py отдаёт98.333% family bounds, run adapters привязаны к старым contrasts | Новый G1/coverage adapter обязателен; документация не выдаёт98-run plan за runnable CLI |
| A11 | P2 | Название HTTP-router легко прочитать как универсальный proxy | Уточнён ограниченный `/v1/work` demonstrator; arbitrary reverse proxy не заявлен |
| A12 | P1 | Последний exploratory pilot известен в другой ветке, отсутствие main нельзя смешать с отсутствием любых наблюдений | Ниже раскрыт negative/inconclusive screen с ограничением доступности raw; не использован для успешности G1 |

Не найдено основания менять формулы или архитектуру dataplane только ради темы. Наличие faithful implementation не доказывает полезность scoring; полный security/performance audit здесь не заявляется.

## Б. Постановка и самостоятельный вклад

Канонические [тема/объект/предмет/цель/задачи](../research/problem-statement.md), краткий [текст для ВКР](../thesis/objectives.md). Объект остаётся обработкой HTTP-запросов эквивалентными stateless-репликами. Предмет расширен до архитектуры/реализации router и стратегии выбора по локальным наблюдениям. Цель сохранена дословно из задания; она является проверяемым намерением, не уже полученным результатом.

Самостоятельный инженерный вклад: lifecycle/accounting с ровно одним release, transport adapter без retry, общая health semantics, стратегии за общей границей, bounded simulator, source/raw/analysis chain и проверяемые сценарии. Это разработка системы с собственными решениями и тестами. DAE — дополнительная конкретная модификация; научная новизна не приписывается. Личное авторство всех строк/инструментальная помощь не устанавливаются автоматически: в записке описывать фактическую роль автора честно.

Существующая библиотека переиспользуема извне через public package. Расширяемость ограничена добавлением policy в исходники пакета, а не runtime plugins. HTTP-адаптер выполняет конкретный контракт тестового сервиса. Для темы в этой зафиксированной области этого достаточно; превращать его в NGINX/Envoy-аналог не требуется.

## В. Ревизия protocol 2

E01 нужен для stable control; E05a — основной degradation/recovery. E03 уже проверяет burst/recovery, E02 даёт ramp, E08 — повторяющийся step; все три не нужны одновременно для минимальной ВКР. F явно включает step-up, burst и возврат. E04/E05b исследуют дополнительные формы heterogeneity и multiple slow replicas. E07 полезен для recovery, но B уже содержит recovery; его особенность — slow warmup, это optional sensitivity. E06a остаётся correctness, E06b process stop не заменяет скрытый freeze. E09 полезен для saturation, но G3 без no_age не изолирует чрезмерный age отвод; новая E включает no_age. E11/E11b нужны как negative mixtures, но не изолируют локальные периодические операции; их broad sweep отложен в пользу D/E.

E10 нужен в сокращённом виде для цены реализации; полная сетка масштабирования не обязательна. CPU transfer повышает внешнюю валидность, но отсутствие CPU серии явно ограничивает вывод timer-моделью. Source pinning, independent blocks, raw/hash, errors/drops и воспроизводимость не являются избыточными и не отменяются.

Подробная [матрица98 runs](../experiments/http-router-amendment-v1.md):35B,15A,18C,12D,12E,6F; 9h28m10s nominal phases плюс отдельно согласуемые calibration/pilot/overhead/startup/reproduction/repeats. Это **план**, не рекомендация немедленно занять ПК. При ограничении бюджета нельзя тайно убрать negative cases и оставить только favorable DAE.

## Г. DAE и методология

[Подробный анализ кода](../research/dae-code-review-20261104.md) отвечает на age, fast/slow, in-flight, timeout/recovery, цену и Peak equivalence. Age корректно считается с reservation самого старого живого lease, но не знает свободных workers. Есть тесты раннего изменения выбора и отрицательного long-job примера. Time-weighted EWMA чувствительна к порядку близких completions. Peak pinned scalar подтверждён первоисточниками; floor10ms отсутствует.

`analysis/cohorts.py` использует send cohorts с drain, errors в SLO numerator, nearest-rank success quantiles и отдельный completion throughput. `analysis/bootstrap.py` resamples целые blocks, не requests. Это корректная арифметическая основа; её source/count inputs и scientific eligibility проверяются внешними слоями. Goodput в проекте означает все successes/T, поэтому для новой цели нужен также SLO-goodput. Нельзя выдавать p99 успешных за latency всех запросов или среднее p99 bins за квантиль cohort.

Существующая reaction/stabilization метрика10s×3 ретроспективна и не подходит для фриза1.25s как единственная метрика. C получает raw1/2s windows, actual-event uncertainty и counts; стабильность плато остаётся отдельным диагностическим показателем. Open arrival-rate профиль не является Poisson или автоматически реальным traffic. Форма synthetic step/burst обоснована проверкой transient, не репрезентативностью всех сервисов. Python simulations не считаются измерением Go-router.

## Известный exploratory pilot и границы evidence

Прочитан committed [отчёт 02.11 в отдельной ветке](https://github.com/hedw1qqq/adaptive-request-routing/blob/e2064df/docs/development/dae-pilot-20261101-review.md). Он сам основан на предоставленной автором сводке, без локальных raw у рецензента. Здесь независимый raw replay этого пилота не проводился. По отчёту это один последовательный блок no_age→DAE→Peak,1050RPS,не protocol2 main: early5s violations=0 у всех; за60s DAE6/62998 против0/63000 у двух comparators, HTTP errors0. Это **сообщённое наблюдение**, не доказанная причинность age и не воспроизведённый результат текущего аудита. Full p95/p99 ranking не используется для выбора primary победителя.

Этот screen демонстрирует риск floor endpoint, fixed-order confounding и необоснованного обещания DAE. Он не доказывает, что DAE всегда хуже. Будущий дизайн/окна нельзя выдавать за придуманные до этого screen; main seeds/blocks должны быть независимы. Форензический CLI из той ветки отсутствует в audited HEAD, поэтому не рекламируется как доступная здесь команда.

## Д. Остаток реализации и готовность

[Scoped plan W1–W7](../architecture/http-router-study-plan.md) фиксирует модули, contracts/state, dependencies, risks и verification. Приоритет: новый planner/G1 analysis, pause/long-job contracts, C3/headroom/precision, short qualification и freeze. Формулы DAE не требуют изменения для завершения инженерной ВКР.

Готово содержательное инженерное ядро и большая часть экспериментального pipeline. Не готово: final calibration/qualification, новая scenario implementation/analysis, зарегистрированная итоговая серия, clean reproduction финального пакета, полный текст и согласование оформления/регламента. Отсутствие выигрыша DAE не уничтожает инженерный результат. Отсутствие подтверждения G1 требует прямо признать недостижение заявленного количественного снижения; оно не может быть скрыто фразой «любой алгоритм выиграл».

## Е. Изменения и проверка

Актуализированы README/status/handoff, problem/objectives/contribution/introduction, practical relevance, architecture/API, требования/приёмка/DoD и планы записки/защиты. В старые protocol2 entry points добавлена явная ссылка на предложенное дополнение; их численные H1–H5/S1–S7 и исторические ADR/evidence сохранены. Новые документы: этот аудит, ADR0068, P2-HTTP-1, разбор DAE и scoped implementation plan. Презентация/бинарные документы, raw/configs, алгоритмы и чужие незакоммиченные файлы не изменялись.

Перечень файлов (38 Markdown, включая5 новых):

| Файлы | Содержание изменений |
|---|---|
| `README.md`, `PROJECT_STATUS.md`, `HANDOFF_TO_SOL.md` | Новая тема, навигация, актуальный checkpoint, границы committed/uncommitted и очереди работ |
| `docs/adr/0068-http-router-thesis-scope.md` (новый) | Решение об инженерной постановке и отдельном будущем design |
| `docs/development/http-router-topic-audit-20261104.md` (новый) | Этот аудит, findings, готовность, evidence и перечень изменений |
| `docs/experiments/http-router-amendment-v1.md` (новый) | G1,98 runs, параметры, статистика, negative controls и deferred scope |
| `docs/research/dae-code-review-20261104.md` (новый) | Анализ всех policies, age/fast/slow/health/cost и источников Peak |
| `docs/architecture/http-router-study-plan.md` (новый) | W1–W7, контракты pause/exposure/analysis, риски и acceptance |
| `docs/research/problem-statement.md`, `contribution.md`, `relevance.md` | Объект/предмет/цель, реализованный вклад и практическая значимость |
| `docs/research/hypotheses.md`, `literature-review.md` | Отдельный G1 и граница исторических H1–H5; роль обзора в разработке |
| `docs/thesis/objectives.md`, `introduction-draft.md`, `thesis-outline.md`, `chapters-plan.md`, `defense-plan.md`, `results-checklist.md` | Единая постановка, инженерная линия записки/защиты и фактические/будущие результаты |
| `docs/architecture/system-overview.md`, `components.md`, `public-api.md`, `interfaces.md`, `algorithms.md` | Назначение системы, границы extension/proxy, Decision и актуальные adapters; формулы сохранены |
| `docs/experiments/methodology.md`, `scenarios.md`, `statistical-analysis.md`, `configurations.md`, `reproducibility.md`, `metrics.md` | Область protocol2 и ссылка на отдельное дополнение, точные метрики/clock status |
| `docs/requirements/technical-specification.md`, `functional.md`, `non-functional.md`, `acceptance-criteria.md` | Разработка уже существует; scope и обязательность по design; без ложного registry |
| `docs/development/definition-of-done.md`, `roadmap.md`, `milestones.md`, `tasks.md` | Инженерная приёмка отдельно от эффективности; T-ID сохранены, deferred не Done |

04.11.2026, чистая отдельная рабочая копия от31fc925, Go1.27.2 windows/amd64:

- `go test ./routing ./internal/router ./internal/health ./internal/replica ./internal/contracts ./cmd/router ./cmd/replica` — PASS,7 пакетов.
- `go test -race ./routing ./internal/router ./internal/health ./internal/replica` — PASS,4 пакета.
- `go test ./...` из `tests/consumer` — PASS, внешний модуль.
- `go vet` для тех же7 основных пакетов — PASS.
- Existing Python `test_analysis_cohorts.py` и `test_analysis_bootstrap.py` через проектный venv —18 tests PASS; это текущая арифметика protocol2, не тесты ещё не написанного G1 adapter.
- Проверены665 relative Markdown targets/anchors, code fences и отсутствие старой темы в изменённых документах; `git diff --check` — PASS. Одноразовая арифметическая проверка:98 runs,21840s measurement,34090s nominal phases,42910s при warmup180.
- Сравнение с HEAD подтвердило неизменность исходных тел algorithms/scenarios/methodology/statistical-analysis/hypotheses за добавленным scope banner. Diff содержит только Markdown; старые ADR/evidence/raw/config/source не менялись.

Это bounded correctness/offline checks, не measurement series. Docker/k6/benchmarks и длительные нагрузки не запускались; Linux race/full CI в этой ревизии не заявляются. Исторический CI billing blocker не считается текущим результатом checks нового PR.
