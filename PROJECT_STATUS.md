# Фактическое состояние проекта

09.10.2026: автор разрешил инженерную реализацию по goal-objective.md. Research protocol2 / public API и schema1. Основная длительная серия отдельно требует согласования бюджета.

## Прогресс и evidence

| Задача | Статус | Свидетельство |
|---|---|---|
| T01 | Выполнено в технической части | 42a33e8, [host inventory](docs/development/host-inventory.md), scope из явного поручения; нормы кафедры явно неизвестны |
| T02 | Выполнено | 04f509b, 18 JSON schemas v1, strict validator, 8 unittest tests в pinned Python venv; [toolchain lock](toolchain.lock.json) |
| T03 | Выполнено | 51bd97e; чистый checkout, внешний consumer, Windows tests/vet/build, Linux race; hosted CI 37989363925 success |
| T06 | Выполнено | 609bfa9; [lifecycle verification](docs/development/t06-verification.md); hosted CI 37989564677 success |
| T04 | Выполнено | 0e1fd80; bounded replica, HTTP/admin, cancel/FIFO, fixed CPU work, raw JSONL; [проверка](docs/development/t04-verification.md); hosted CI 38044017430 success |
| T05 | Выполнено | e12ae44; single-attempt HTTP router и CLI; [проверка](docs/development/t05-verification.md); hosted CI 38045330585 success |
| T07 | Полная локальная приёмка; CI reset gate ожидается | 27c08cb core CI 38045967915 success; T11 проверяет estimator recovery всех latency variants; [проверка](docs/development/t07-verification.md) |
| T08 | Выполнено | 508307c; RR sequence/fairness, Random seed/Snapshot/distribution, m0/m1/membership; [проверка](docs/development/t08-verification.md); hosted CI 38046135740 success |
| T09 | Выполнено | 9f88546; Least In-Flight и P2C-LIF; [проверка](docs/development/t09-verification.md); hosted CI 38046384555 success |
| T10 | Core проверен; trace gate после T12 | 7114223; A05/A06/Peak-no_explore; [проверка](docs/development/t10-verification.md); hosted CI 38049061396 success; Issue открыт до trace integration |
| T11 | Локальная приёмка выполнена; hosted CI ожидается | DAE/all variants, negative fixtures, beta-only config, epoch reset, CLI/consumer, race; [проверка](docs/development/t11-verification.md) |
| T12–T28 | Не выполнено | Measurements, runner, analysis, calibration/pilot и научная часть |

[ADR0002](docs/adr/0002-clock-and-epoch-implementation.md) уточняет H2 precision reference по matched DAE/no_age и подтверждает all-live pending в старых epochs. Формула/primary contrasts не изменены. Схемные fixtures — synthetic_test_fixture, не calibration/results.

PR #29 проверен, scheduling-dependent regression tests исправлены, CI 38048572086 success. Merge `d2ae0b1` содержит корректные replica admission/service-end timestamps. [ADR0003](docs/adr/0003-estimator-integration.md) устраняет неоднозначность общего success floor относительно специального A06.

## Окружение и GitHub

Private [repository](https://github.com/hedw1qqq/adaptive-request-routing), main, private [Project №5](https://github.com/users/hedw1qqq/projects/5). Задачи обновляются только с evidence. Windows/WSL2 доступна; Go1.27.2 проверен Windows/amd64 и Linux/amd64. Docker Desktop engine при inventory был остановлен; runtime images/digests ещё не приняты. Локальные toolchain/venv не коммитятся.

## Ограничения и следующий шаг

Router и replica проверены как отдельные Linux-процессы с HTTP success/failure и SIGTERM drain. Compose стенд и исследовательские результаты ещё не готовы. Native precision gate, H1 sample/timeline gate, C_ref/VU/n/warmup, resource isolation и storage не подтверждены. Нормы кафедры/календарь/основной экспериментальный бюджет требует автора; независимый технический путь продолжается.

Следующий критический шаг — T12. T07/T11 Issues закрываются после hosted CI последнего policy milestone; T10 — после trace observer gate. [План](docs/architecture/implementation-plan.md), канонические требования — HANDOFF/API/algorithms/configurations/metrics.
