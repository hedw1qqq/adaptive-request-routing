# Adaptive Request Routing

**Редакция30.11.2026:** [постановка и пять задач](docs/thesis/objectives.md), [ADR0069](docs/adr/0069-http-router-study-revision.md), [P2-HTTP-1 revision2](docs/experiments/http-router-amendment-v2.md), [работы W1–W7](docs/architecture/http-router-study-plan.md). Основной инженерный контраст — P2C-LIF/RR; обязательная независимая проверка DAE — десять троек DAE/no-age/Peak на C и отрицательный D. Добавлен совместный G. Проектный бюджет:12 диагностических +62 независимых workload runs; полный бюджет подготовки шире. Формулы/код не менялись, итоговых scientific claims нет. [Исходный аудит04.11](docs/development/http-router-topic-audit-20261104.md) сохранён как история.

Программная система для ВКР: **«Разработка адаптивного маршрутизатора HTTP-запросов для реплицированного сервиса при изменяющейся нагрузке»**.

**Идёт инженерная реализация.** Реализованы все семь политик routing и абляции, публичный lifecycle, внешний consumer, single-attempt HTTP-router, common health, bounded HTTP-реплики и схемы/CI. Полный экспериментальный pipeline и научные результаты ещё не готовы. Начать с [HANDOFF_TO_SOL.md](HANDOFF_TO_SOL.md); фактическое состояние — [PROJECT_STATUS.md](PROJECT_STATUS.md).

T14: [owned single-run API](docs/development/t14-compose-run-verification.md), [run-compose](docs/development/compose-run-cli.md) и [batch-plan/run-batch](docs/development/batch-cli.md) выполняют create/startup/ACK/producer/clock/events/collect/cleanup. Serial batch, whole-block repeat guards и interruption проверены; T15 general completeness/source/runtime и точность часов остаются открытыми.

## Что разработано и что проверяем

Выбор одной из stateless HTTP-реплик при изменении нагрузки, скорости и доступности. Базовые политики: Round Robin, Random, Least In-Flight, P2C-LIF, P2C-EWMA, P2C-Peak-EWMA. Исследуемая модификация P2C-DAE сочетает две временные шкалы RTT и возраст незавершённых запросов. Её эффективность и научная новизна **не доказаны**; предусмотрены source-pinned Peak baseline, matched DAE/no_age и отрицательные случаи. H1/H2 изолируют age, H3 сравнивает полные политики. Близкий научный предшественник — Hellemans–Van Houdt (R17).

Стек: Go, HTTP/1.1, Docker Compose, k6, Prometheus, Grafana, Python для анализа. Переиспользуемая публичная Go-библиотека routing и один HTTP-router; bounded worker/queue replicas. Retries, hedging, autoscaling, gRPC и согласование состояния не входят в основную работу.

```mermaid
flowchart LR
    K[k6 open workload] --> R[Go router]
    R --> B[Equivalent replicas]
    E[Experiment runner] --> K
    E --> B
    R -. diagnostics .-> P[Prometheus and Grafana]
    B -. diagnostics .-> P
    K --> D[Immutable run artifacts]
    R --> D
    D --> A[Python analysis and thesis]
```

## Навигация

| Раздел | Основные документы |
|---|---|
| Исследование | [Постановка](docs/research/problem-statement.md), [актуальность](docs/research/relevance.md), [обзор](docs/research/literature-review.md), [аналоги](docs/research/related-work.md), [гипотезы](docs/research/hypotheses.md), [вклад](docs/research/contribution.md), [источники](docs/research/references.md) |
| Архитектура | [Обзор](docs/architecture/system-overview.md), [компоненты](docs/architecture/components.md), [контракты](docs/architecture/interfaces.md), [public Go API](docs/architecture/public-api.md), [ADR0001](docs/adr/0001-audit-revision.md), [потоки](docs/architecture/data-flow.md), [решения](docs/architecture/design-decisions.md), [алгоритмы](docs/architecture/algorithms.md) |
| Требования | [Функциональные](docs/requirements/functional.md), [нефункциональные](docs/requirements/non-functional.md), [ТЗ](docs/requirements/technical-specification.md), [приёмка](docs/requirements/acceptance-criteria.md) |
| Эксперименты | [Методика](docs/experiments/methodology.md), [сценарии](docs/experiments/scenarios.md), [метрики](docs/experiments/metrics.md), [конфигурации](docs/experiments/configurations.md), [воспроизводимость](docs/experiments/reproducibility.md), [статистика](docs/experiments/statistical-analysis.md), [визуализации](docs/experiments/expected-visualizations.md) |
| Разработка | [Roadmap](docs/development/roadmap.md), [milestones](docs/development/milestones.md), [задачи](docs/development/tasks.md), [тестирование](docs/development/testing-strategy.md), [руководство](docs/development/implementation-guide.md), [Done](docs/development/definition-of-done.md), [GitHub tracking](docs/development/github-tracking.md) |
| ВКР | [Структура](docs/thesis/thesis-outline.md), [введение](docs/thesis/introduction-draft.md), [цели](docs/thesis/objectives.md), [главы](docs/thesis/chapters-plan.md), [защита](docs/thesis/defense-plan.md), [результаты](docs/thesis/results-checklist.md) |

## Как продолжить

Для защиты доступна [короткая демонстрация `/v1/work`](docs/development/http-router-demo.md) с двумя репликами, P2C-LIF, замедлением и восстановлением. Там же приведена команда офлайн-пересчёта сохранённой когорты.

1. Прочитать handoff, AGENTS и канонические контракты.
2. Проверить фактический прогресс T01–T13 и открытые вопросы оборудования/кафедры в PROJECT_STATUS.
3. Продолжить T15 accounting/provenance и общую приёмку T14; [генератор](load/README.md), [control executor](docs/development/t14-control-verification.md), [owned Docker](docs/development/t14-docker-verification.md) и [batch CLI](docs/development/batch-cli.md) реализованы, precision gates ещё не пройдены.
4. До main runs завершить calibration, pilot и preregistration.

Проверенные команды (Go1.27.2, Python≥3.10):

```text
go test ./...
go vet ./...
go build ./...
go run ./cmd/router --version
python -m pip install -r requirements/schema.lock
python -m unittest discover -s tests -p test_contracts.py
```

Отдельный consumer: из `tests/consumer` выполнить `go test ./...`. Linux correctness gate дополнительно выполняет `go test -race ./...`; shared CI не измеряет научную эффективность.

Проверенный расчёт protocol2: `go run ./cmd/experiment plan --primary-blocks 10` (468 unique jobs) или `--primary-blocks 20` (738). JSON содержит paired order, budgets и неизвестные costs/prerequisites. Это старый план protocol2, не P2-HTTP-1 и не запуск серии. Owned execution/Compose реализован, общая scientific приёмка T14 остаётся открытой. [Planner evidence](docs/development/t14-planner-verification.md).

По умолчанию mode=budget, preliminary=true: можно менять budgets и три E09 alpha через `--e09-rates`. Проверка зарегистрированных параметров: `go run ./cmd/experiment plan --mode registered --registration <path.json>`; файл и pilot provenance описаны в [configurations](docs/experiments/configurations.md). Registered mode проверяет phases/rates/hash sources, но не подтверждает precision/calibration и не разрешает main series.

Функциональный Compose стенд: после установки `requirements/schema.lock` выполнить `python -m scripts.compose_functional` при доступном Docker engine Linux/amd64. Он собирает app image, запускает4replicas/router/Prometheus/Grafana/k6, проверяет raw и counters и очищает только свой project. Это короткая проверка ПО, не научный эксперимент. [Инструкция](infra/README.md), [evidence](docs/development/t14-compose-verification.md). Canonical job resolver, owned run/collect и serial batch готовы; scientific classifier/calibration provenance ещё не готовы. [Single CLI](docs/development/compose-run-cli.md), [batch CLI](docs/development/batch-cli.md).

Проверка конфигурации без запуска: `go run ./cmd/experiment validate --config tests/fixtures/contracts/config-valid.json`. Подготовка load-plan: `go run ./cmd/experiment resolve --config tests/fixtures/contracts/config-valid.json --run-id synthetic_check --endpoint http://router:8080/v1/work`. JSON output содержит explicit config, stages и проектные measurement offsets; C_ref/VU/resources fixture синтетические, `research_results=false`. [Контракт](docs/adr/0009-config-load-resolution.md), [проверка](docs/development/t14-config-verification.md). Canonical resolver доступен как `resolve-job --config <common-template> --plan-key <key from plan> --run-id <new-id> --endpoint <URL>`; [спецификация](docs/adr/0010-canonical-job-resolution.md) и [проверка72fixtures](docs/development/t14-job-verification.md). Single owned Compose run/collect доступен через run-compose, serial batch/repeats — через run-batch; итоговая приёмка T14 отдельно.

Самостоятельная реплика (данные 8081, admin/readiness 9081, JSONL в stdout):

```text
go run ./cmd/replica --id replica-1 --run-id manual --workers 4 --queue 64
```

По умолчанию delay 10 ms и 256 символов результата; CLI имеет явные flags для workload/seed и listener. CPU-профиль требует `--profile cpu --cpu-iterations <фиксированное число>`, число определяется поздней калибровкой.

Во втором терминале маршрутизатор (данные 8080, health 9080):

```text
go run ./cmd/router --run-id manual --replica replica-1=http://127.0.0.1:8081 --replica-admin replica-1=http://127.0.0.1:9081
```

Work request: POST `http://127.0.0.1:8080/v1/work`, Content-Type application/json, body `{"schema_version":1,"run_id":"manual","request_id":"manual:0","work_index":0,"work_class":"short"}`. Другие цели задаются повторением `--replica ID=URL` и `--replica-admin ID=URL`; `--policy random` выбирает Random (исследовательский ID A02). CLI использует публичные PolicyID, YAML research ID будет разрешать runner. Также реализованы `p2c_ewma`, `p2c_peak_ewma`, `p2c_dae`; DAE допускает `--variant no_age`, `single`, `no_explore`, Peak — `with_age` и `no_explore`. Health использует readyz probes и passive failures: 3 failures→DOWN, cooldown2s, затем 2 successful probes→UP. Probe transport отдельный, без использования worker slots. Router JSONL пишется в stdout; `/metrics` доступен на admin порту router/replica. Pair traces и health events включаются `--trace-file <new-path> --trace-rate .01 --observation-seed 1 --health-file <new-path>`. Эти файлы создаются эксклюзивно; используйте разные новые пути. Compose/runner и Grafana functional integration реализованы; scientific приёмка — T14; [подробности наблюдаемости](observability/README.md).

Native coordinator на caller-owned endpoints:

```text
go run ./cmd/experiment run-native --resolution tmp/resolution.json --admin-targets tmp/admin-targets.json --output tmp/native-new --k6 <path-to-pinned-k6> --purpose functional --timeout 10m
```

Resolution — полный JSON output `resolve`, admin-targets — массив id/origin всех реплик с matching run identity; новый output directory не существует, родитель существует. Проверяются boot/readiness, initial ACK; k6/control сохраняют raw/hash/receipt. Только state events. [API/CLI fixture и ограничения](docs/development/t14-native-run-verification.md). Completed receipt не подтверждает научный seal или полное measurement window.

Service config mode использует сохранённый normalized config JSON/YAML (не весь resolution envelope):

```text
go run ./cmd/replica --config tmp/config.json --run-id my-run --id replica-1 --listen 127.0.0.1:8081 --admin-listen 127.0.0.1:9081
go run ./cmd/router --config tmp/config.json --run-id my-run --replica-admin replica-1=http://127.0.0.1:9081 --replica-admin replica-2=http://127.0.0.1:9082 --health-file tmp/my-run-health.jsonl --trace-file tmp/my-run-trace.jsonl
```

Пример предполагает N2 и соответствующие data URLs в config; обе replicas запускаются отдельно с разными id/listeners. Пути raw должны быть новыми. Experiment flags вместе с config запрещены; начальные состояния и timeline применяет runner через Controller, сервисы их самостоятельно не исполняют. [Точный contract и actual CLI verification](docs/development/t14-service-config-verification.md). Owned single-run доступен через run-compose; serial batch/repeats — через run-batch с сохранёнными schedule/limits; [команды и ограничения](docs/development/batch-cli.md).

## Offline analysis

Для существующего closed batch создайте `tmp/analysis-inputs.json`: `{"batches":[{"root":"raw-batch"}]}`. Здесь raw находится в `tmp/raw-batch`: paths относительны inputs JSON. Для нескольких batch перечислите все descriptors; independent source/compiler/registration options описаны в [ADR0043](docs/adr/0043-immutable-analysis-cli.md).

```text
.venv/Scripts/python.exe -m analysis analyze --inputs tmp/analysis-inputs.json --output tmp/analysis-new
.venv/Scripts/python.exe -m analysis verify --input tmp/analysis-new
```

Output должен быть новым и находиться вне raw/evidence. Analyze заново проверяет raw и публикует analysis.json/inputs.json/checksums.sha256; ошибки и unknown сохраняются. Verify подтверждает только storage integrity. Scientific precision/freeze и полный V01–V12 ещё не завершены; [фактические проверки CLI](docs/development/t17-analysis-cli-verification.md). Команды не запускают нагрузку или основную серию.

Статические figures требуют дополнительных exact dependencies:

```text
.venv/Scripts/python.exe -m pip install -r requirements/analysis.lock
.venv/Scripts/python.exe -m analysis figures --input tmp/analysis-new --output tmp/figures-new --data-label "DESCRIPTIVE FUNCTIONAL DATA"
.venv/Scripts/python.exe -m analysis verify-figures --input tmp/figures-new
```

Доступны 11 adapters: V01–V07 и V09–V12. V01 показывает offered rate против goodput/successful full-call p99/errors отдельными точками; direct и router, разные resource/timing profiles разделены. V03–V05 используют raw events; V06 сохраняет заданную E09 α и фактическую measurement rate; V09 показывает только проверенные matched exploratory effects. Все12IDs входят в catalog; V08 остаётся not_implemented. Missing values не заменяются curves/zero, неполный nominal sample не получает aggregate CI. PNG/SVG/CSV и source hashes публикуются в новом каталоге; для synthetic inputs обязательно указывать `SYNTHETIC TEST DATA`. Render/storage verification не подтверждает scientific eligibility. [Проверки/остаток](docs/development/t17-secondary-verification.md).

Для auxiliary direct/equal calibration raw без execution receipt используется отдельный offline reader по [ADR0063](docs/adr/0063-capacity-analysis-adapter.md). Создайте descriptor `{"calibrations":[{"root":"../calibration/raw-directory"}]}`; path считается относительно descriptor file. Не подставляйте cached report вместо raw tree.

```text
.venv/Scripts/python.exe -m analysis calibrations --inputs experiment-data/analysis/calibration-inputs.json --output experiment-data/analysis/calibration-new
.venv/Scripts/python.exe -m analysis figures --input experiment-data/analysis/calibration-new --output experiment-data/analysis/calibration-figures-new --data-label "DESCRIPTIVE CALIBRATION DATA"
```

Reader повторно проверяет manifest/SHA, сохранённый план, producer/client/physical records и расчёт measurement cohort. Failed/legacy/quality-invalid observations сохраняются unavailable. Ни один путь не назначает C_ref, не подтверждает metrology/source/resource gates и не запускает Docker или HTTP. [Проверки V01](docs/development/t17-capacity-verification.md).

## Честность и воспроизводимость

Источники проверены 09.10.2026; изменяемые API/версии перепроверяются при реализации. Условия кафедры предварительны. Гипотезы, проектные пороги и измеренные результаты разделяются. Raw data хранятся локально вне Git с manifest/checksums; каждый публикуемый вывод должен быть восстановим из них. По решению автора внешнее резервное хранилище пока не используется: независимая копия T15 не выполнена. Для limited pilot это не блокер; объём данных и резервное копирование отдельно оцениваются перед основной серией.

## Исторический план protocol 2

Матрица S1–S7 предусматривает 468 запусков при n=10 или 738 при заранее выбранном n=20. Pilot, calibration, E10 и reproduction учитываются отдельно. Native H2 timing без DNS/connect измеряется отдельно от полного клиентского вызова. Текущая программа ВКР описана в редакции 2 P2-HTTP-1. Форматы HTTP, схемы и публичный API сохраняют версию v1.

[Приватный GitHub Project](https://github.com/users/hedw1qqq/projects/5) содержит roadmap T01–T28 по этапам, приоритету и сложности. Длительная основная серия требует отдельного согласования бюджета.

Цель ВКР: «Разработать адаптивный маршрутизатор HTTP-запросов для реплицированного сервиса и экспериментально оценить, снижает ли он по сравнению с циклической маршрутизацией долю запросов, для которых клиент не получил корректный ответ за отведённое время, при изменении интенсивности запросов и производительности реплик». Это проверяемое намерение, не измеренный результат. Инженерный продукт включает пакет `routing` и адаптер `/v1/work`; произвольный reverse proxy и runtime plugin registry не заявлены.
