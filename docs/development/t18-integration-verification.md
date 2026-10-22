# T18 — интеграция перед ограниченным пилотом

22.10.2026. Исходный main `80afa4596d457a318e704271f544bb5f57b6c563`. Функциональные проверки ниже не измеряют эффективность политик и не закрывают scientific gates AC07/AC10–AC12.

## Найденный пробел и изменение

Существовали policy/formula/race suites, общий health recovery всех latency variants и HTTP fault test только для Round Robin. Теперь `internal/health/integration_test.go` проверяет E06a-подобный injected500→all-down/no_healthy→cooldown→HTTP probes→recovery для всех12зарегистрированных профилей: семь default policies, Peak/no_explore/with_age, DAE/no_age/single/no_explore. Шесть router terminals соответствуют пяти physical attempts; no_healthy не создаёт upstream request/reservation.

`internal/health/http_concurrency_test.go`: для каждого профиля32конкурентных запроса через настоящий HTTP-router и две настоящие bounded replica pools, затем отмена33-го запроса после начала выполнения. Channel barrier доказывает перекрытие минимум двух worker executions без sleeps. Проверены response identity/body, ровно один router/physical terminal на request, client_cancel без estimator feedback, после drain нулевые workers/queue/reservations. Production API и формулы не изменены.

## Проверки

- Native Go1.27.2: `go test ./...`, `go vet ./...`, `go build ./...` — PASS. Логи `tmp/t18-go-{tests,vet,build}-20261022.log`.
- WSL Ubuntu22.04 / Go1.27.2: `go test -race ./...` и внешний `tests/consumer` с `-race` — PASS. Лог `tmp/t18-linux-race-20261022.log`; gofmt/diff checks чистые.
- Dependency audit `go list -deps ./routing`: нет imports проекта кроме public routing; нет net/http или Prometheus. Существующие Peak Get/Snapshot/observer invariance tests выполняются общим suite; их семантика не переписывалась.
- Реальная последовательная Compose-матрица: `python -m scripts.compose_functional --policy <policy>`, первый run с build, остальные `--no-build`. Каждая из семи default policies:89client=89router=89physical successful terminals, четыре реплики, zero writer losses, complete boots, generator без drops; Prometheus пять targets и Grafana11panels проверены API. Это3s/30rps functional fixture, не calibration/C_ref/pilot. Меньше90arrivals на границе stage не переименованы в drops.
- После матрицы отдельно проверено отсутствие всех owned containers/networks по exact project labels;7/7 PASS. Логи `tmp/t18-compose-policy-matrix-20261022.log`, `tmp/t18-compose-<policy>-20261022.log`, `tmp/t18-matrix-independent-20261022.log`. UI rendering не заявляется.

| Policy | Raw directory в experiment-data/functional/ | Inventory SHA-256 |
|---|---|---|
| Round Robin | arr-functional-54671b8451e9 | 5051bba310d691216e947d70d60fe9292b03b781c018a3e65b3afc5ffa99cd4a |
| Random | arr-functional-840b839c8b77 | b6e3e901269322ddc8dda948e22b179c93ef3c923a0a2d6814088b63af87b77a |
| Least In-Flight | arr-functional-91186ab7aa60 | 4112519c32dad995f329a0ef1844876df11565be1b70d33e566d1f42c8bb19cc |
| P2C-LIF | arr-functional-c057254b61ea | 8756f6d8e8a824802c9780a0f3235fed7f9220df47e4cddfcf35ae2d7dfeacad |
| P2C-EWMA | arr-functional-d15bb8233e1f | 52410cc6133d3892d1d018960dad05dfcd50a8eb04179349aa4a43a5f23153e0 |
| Peak EWMA | arr-functional-721d8aa65aff | 17db1997a99bdcfdfbfdee355dfc9090633902fe024e379411cc5567a0989b97 |
| DAE | arr-functional-17fd7c2a498d | e4d7b334e24137a9dd2ccb69d68b3729005782187908c3bfc96b36d9a4851ed1 |

Manifest в experiment-data/manifests/, общий catalog-20261022.json и SHA256SUMS-20261022.394files snapshot SHA-256 проверены. Старые functional fixtures не имеют execution receipt: их file inventory — storage evidence, не retained execution seal; строгий archiver не ослаблен. Два owned E11 attempts сохранены существующим archive→restore с проверкой inventory, включая aborted attempt. Исходные tmp trees не изменены.

## Независимое повторение анализа

`git clone --local --no-hardlinks --branch main . tmp/t18-clean-80afa45-20261022` создал чистый checkout80afa45. Его Python module повторно прочитал реальный owned E11 `functional_e11_class_e7813614d112`: полный result object совпадает с исходным,90measurement terminals, raw inventory `075f1f061e357ecc9d1548078488d957118f888d3175a465506510952dac604d`. Новый serialized report SHA `9d05f98e8592f0b9d0d911db436ec5eaf48abf850fbbff67e72ce825f97b5e34`; файл experiment-data/analysis/t18-clean-real-analysis-20261022.json. Использована существующая venv с pinned dependencies; `pip check` PASS. Это independent code checkout с теми же локальными raw/environment, не воспроизведение на другом оборудовании и не повторный научный run.

## Остаток и переход к T16

Существующий CI выполняет compiled-service projection, real process stop/start, parent cancellation, raw/retention/source checks и synthetic analysis exports из checkout; точный актуальный SHA/CI фиксируется PROJECT_STATUS. Forced-kill tail без shutdown по-прежнему unknown (O08): correctness классификации не превращается в scientific E06b completeness. Unknown native precision, actual resource isolation, calibration и preregistration не повышены. Общая T18/AC02–AC08 приёмка не объявлена полностью закрытой.

Автор выбрал текущий Windows/WSL/Docker Desktop для T16. Локальные артефакты достаточны для functional/limited pilot; независимый backup T15 не выполнен, перед main требуется отдельная оценка. Дальше — direct replica и generator calibration, затем bounded matched pilot; не повторять эту функциональную матрицу без нового дефекта.
