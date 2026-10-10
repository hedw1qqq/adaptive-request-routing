# T14 — canonical job resolution

10.10.2026. [ADR0010](../adr/0010-canonical-job-resolution.md). Шаг подготовки конфигураций реализован; запуск/collection T14 ещё не завершены.

Commit1c6915a; [CI38081064888 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38081064888): Go/vet/build/race/consumer, schemas и полный72fixture checker с native Linux k6, container-functional.

## Что проверено

`NewJobResolver` строит Plan из PlanOptions, хранит immutable normalized common template и разрешает только его canonical keys. CLI `resolve-job` использует общий parser plan flags; registered запрещает overrides даже при совпадающем значении. Выход имеет [job-resolution schema](../../schemas/v1/job-resolution.schema.json), включающую Config/load-plan/Job/PlanBinding и template hash. Go/Python schema references разрешаются офлайн. `research_results=false`, `h2_eligible=false` обязательны: registration/file integrity не подменяют scientific gates.

Go tests проходят для **всех468/738 jobs**: duration, seeds и observation seed, policy parameters, initial state, event schedule, registration source/rates и ownership возвращаемых значений. Для H1/H2 full Config и LoadPlan совпадают после изменения только variant/β у no_age. Шесть S1 scenarios проверены таким сравнением. Literal timeline tests покрывают E01–E11b, включая16стадий E08 и смеси5/105 и6/86ms. Nondefault E09 [.65,.85,1.05] — synthetic integrity fixture; source/input corruption отклоняется LoadRegistration.

Common template должен быть healthy homogeneous default. CPU требует собственного template/C_ref/fixed iterations; delay template отклоняется для CPU Job. Typed/raw initial states проверяют count/order/duplicates/ranges и не изменяют measurement events. NewJobResolver отклоняет tuned policy, no_age baseline, изменённые protocol common settings и неожиданные исходные faults. Resolver не мутирует template; изменения возвращённого Config/Job/PlanBinding не влияют на следующие Resolve.

## Проверка разных реализаций

`tests.job_resolution_check` проверяет Go CLI → Python wrapper/config/load schemas → pure pinned k6 validation, без HTTP-нагрузки. 69уникальных cell/method конфигураций первого блока плюс3registered E09 = **72fixtures**. Planned counts сравниваются с независимыми literal values: например E02=294000, E03=174000, E07=219000, E08=315000 при synthetic delay C_ref1000 и warmup90. CPU fixture имеет отдельную C_ref500 и iterations1000; это не калибровка. Actual marker: `ARR_JOB_RESOLUTION 72 passed research_results=false`.

Команды Linux/CI:

```text
go test ./internal/experiment ./cmd/experiment
go build -o tmp/experiment-job-check ./cmd/experiment
python -m tests.job_resolution_check --experiment tmp/experiment-job-check --k6 tmp/k6-v2.3.0-linux-amd64/k6 --output tmp
go test -race ./...
python -m unittest discover -s tests -p test_*.py
```

На Windows build `.exe` и `--prepare-only` сохраняют72проверенных Go/Python fixtures и check.mjs с `k6_pending=true`; затем выполнить `check.mjs` native k6 через WSL. `--prepare-only` не объявляет k6 success. Artifacts создаются в новом owned `tmp/arr-job-fixture-*`, scientific flags false. CI исполняет полный checker с pinned k6, сохраняет marker и проверяет его (k6 script exception exit0 сам по себе не success).

Windows общие tests/vet/build и external consumer, Linux race, Python17tests проходят. Нужные начальные состояния теперь представлены в config, но actual initialization ACK/barriers ещё требуют runtime. Template hash подтверждает normalized input bytes, не C_ref/VU feasibility/resource isolation. До научной серии остаются T14 lifecycle/timing/interruption/repeats и T15/T16/T19 gates.
