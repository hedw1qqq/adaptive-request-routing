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
| T07 | Выполнено | 27c08cb core; aab99f1 estimator recovery всех latency variants, hosted CI 38049440038 success; [проверка](docs/development/t07-verification.md) |
| T08 | Выполнено | 508307c; RR sequence/fairness, Random seed/Snapshot/distribution, m0/m1/membership; [проверка](docs/development/t08-verification.md); hosted CI 38046135740 success |
| T09 | Выполнено | 9f88546; Least In-Flight и P2C-LIF; [проверка](docs/development/t09-verification.md); hosted CI 38046384555 success |
| T10 | Выполнено | 7114223 core, 7cc1a51 trace integration; [проверка](docs/development/t10-verification.md); hosted CI 38051882456 success |
| T11 | Выполнено | aab99f1 DAE/all variants; hosted CI 38049440038 success; [проверка](docs/development/t11-verification.md) |
| T12 | Выполнено | e21b4c0 receipt, 7cc1a51 raw/trace/health/metrics/dashboard artifacts; hosted CI 38051882456 success; [проверка](docs/development/t12-verification.md); Grafana runtime gate — T14 |
| T13 | Выполнено | 559138b; hosted CI 38052664739 success, включая k6 functional/schema checks; [проверка](docs/development/t13-verification.md); precision bound не установлен |
| T14 | В работе: planner/config/jobs, Compose/control, owned Docker и raw boot correlation | 468/738 jobs, paired order и registered provenance; [planner](docs/development/t14-planner-verification.md), [config checks](docs/development/t14-config-verification.md), [job checks](docs/development/t14-job-verification.md), [Compose evidence](docs/development/t14-compose-verification.md), [boot checks](docs/development/t14-boot-verification.md); научный runtime ещё не реализован |
| T15–T28 | Не выполнено | Artifacts, analysis, calibration/pilot и научная часть |

Producer clock milestone10.10.2026: actual k6 scenario.startTime/first-iteration ARR_ANCHOR, optional3setup probes, bounded host handler/one-shot Bind и offline-recomputable conditional interval реализованы по [ADR0013](docs/adr/0013-producer-clock-binding.md). Native pinned k6 bound/passive/failed-probe checks, Go/race, Python21tests и4Go→Python records проходят;161k6assertions и9functional scenarios/224client events/9anchors проверены. [Evidence](docs/development/t14-producer-clock-verification.md). Clock bound=null/H1/H2=false: это не precision certification. Docker producer/private listener/streaming runtime integration ещё требуется.

Boot observation milestone11.10.2026, commit6f19535: [ADR0014](docs/adr/0014-replica-boot-observation.md), boot_id/terminal_sequence, readonly boot endpoint и startup/graceful shutdown records реализованы; [CI38126487102 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38126487102) по всем3jobs. Windows all-Go/test/vet/build, focused Linux race и Python25tests прошли. Real Docker fixture arr-functional-09f9c431ecff: два разных replica4boots,89client/router/physical terminals без gaps/losses,8validated control rows и owned cleanup; graceful physical_complete=true, research_results=false. [Evidence](docs/development/t14-boot-verification.md). Missing shutdown оставляет неизвестный хвост; active-kill completeness, полный runner/T15 и precision gates открыты.

Native active-kill characterization: реальный replica child принудительно завершён после executing=1. Клиент получил502/transport_error, router сохранил один terminal и inflight0; physical stdout только boot. Windows3повтора, Linux race3повтора и Go→Python raw audit прошли, actual tail unknown/physical_complete=false. [Evidence](docs/development/t14-boot-verification.md). Полная crash accounting/научный E06b этим не подтверждены.

11.10.2026: producer commit bc9140e — [CI38085836683 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38085836683) по всем3jobs. [PR#30](https://github.com/hedw1qqq/adaptive-request-routing/pull/30) проверен и слит в main merge93e7427: OwnedDocker теперь отвергает unexpected StartedAt/restart history, разрешённый Start атомарно принимает verified generation. Windows focused tests/vet и Linux focused race3повтора прошли; exact head9265103 — [CI38086362071 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38086362071), включая real stop/start/readiness. [Review](https://github.com/hedw1qqq/adaptive-request-routing/pull/30#issuecomment-6107171054). Public contracts/formулы не изменены; O08/precision/full T14 остаются открытыми.

OwnedDocker milestone10.10.2026: commit b0f74cc, [CI38084514672 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38084514672) во всех3jobs, включая свежий Linux owned stop/start/readiness+functional Compose. Local Windows tests/vet/build, Linux race, Python19, native child bounds/cancel и real pre-traffic stop/start+generation+readiness прошли. Fixture arr-functional-81048c980ddf затем прошёл k6/raw/metrics/drain/owned cleanup;8timeline rows strict validated. [ADR0012](docs/adr/0012-owned-docker-process-control.md), [evidence](docs/development/t14-docker-verification.md). Scientific run отсутствует; actual producer anchor/boot accounting/O08/collection ещё открыты.

Control executor: e22e779/61946fc, [CI38082769842 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38082769842) по всем3jobs. Exact ACK/UTF8/UTC/timeout/cancel, parallel targets, measured phase bounds и immutable ownership проверены; Go/Python19fixtures/76rows, Python18tests,140k6assertions,72job fixtures и container-functional проходят. [ADR0011](docs/adr/0011-control-timeline.md), [evidence](docs/development/t14-control-verification.md). На этапе61946fc adapter был fake-only; текущий следующий Docker milestone указан отдельно. Producer anchor/collection/H1/H2 gates остаются открытыми.

[ADR0002](docs/adr/0002-clock-and-epoch-implementation.md) уточняет H2 precision reference по matched DAE/no_age и подтверждает all-live pending в старых epochs. Формула/primary contrasts не изменены. Схемные fixtures — synthetic_test_fixture, не calibration/results.

Ревью 10.10.2026: commit116812e, [CI38054933769 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38054933769); [ADR0007](docs/adr/0007-plan-registration-and-error-status.md) и исправления T13/T14. HTTP status↔error_code проверяется до классификации; 140 pinned k6 assertions и9 functional scenarios проходят, включая418/queue_full. E09 configurable; budget preliminary отделён от registered parameters, для которых проверены phases/n/seed/rates и pilot evidence hashes. Python suite10 tests/22 schemas, Windows Go test/vet/build и Linux race прошли. Все224 client events,9 load plans и9 summaries strict validated. Новые fixtures не являются pilot data; main protocol не заморожен.

Открытый P1: native absolute error bound не установлен; h2_eligible=false. До T16 precision evidence и matched pilot reference, затем T19, вывод H2 о5% non-inferiority запрещён. Registered planner precision_gate не закрывает. T14 остаётся In Progress до runtime acceptance.

PR #29 проверен, scheduling-dependent regression tests исправлены, CI 38048572086 success. Merge `d2ae0b1` содержит корректные replica admission/service-end timestamps. [ADR0003](docs/adr/0003-estimator-integration.md) устраняет неоднозначность общего success floor относительно специального A06.

## Окружение и GitHub

Private [repository](https://github.com/hedw1qqq/adaptive-request-routing), main, private [Project №5](https://github.com/users/hedw1qqq/projects/5). Задачи обновляются только с evidence. Windows/WSL2 доступна; Go1.27.2 проверен Windows/amd64 и Linux/amd64. Исторический Docker inventory — docs/development/host-inventory.md; актуальное container evidence ниже. Локальные toolchain/venv не коммитятся.

10.10.2026 engine доступен. Commit0df607d; [CI38077805473 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38077805473), включая новый container-functional job из clean Linux checkout. Пять official images pulled и pinned по RepoDigests в infra/images.lock.json; actual DAE/Peak functional Compose runs прошли raw/counter/drain/owned cleanup checks. Prometheus5targets, Grafana11panels API import и browser rendering проверены. App nonroot/read-only; CPU/GOMAXPROCS/limits functional, не подтверждённая resource isolation. [ADR0008](docs/adr/0008-functional-compose-stack.md), [инструкция](infra/README.md). Scientific runs отсутствуют.

## Ограничения и следующий шаг

Router и replica проверены как отдельные Linux-процессы и в коротком functional Compose с HTTP и SIGTERM drain. Functional stack готов, научный runner и исследовательские результаты ещё не готовы. Native precision gate, H1 sample/timeline gate, C_ref/VU/n/warmup, resource isolation и storage не подтверждены. Нормы кафедры/календарь/основной экспериментальный бюджет требует автора; независимый технический путь продолжается.

Следующий критический шаг — active-kill accounting/O08, затем run/collect с ProducerClock/private listener/streaming Docker producer, resources/repeats/interruption. Готовые Controller, OwnedDocker и raw boot correlation проверены: [control](docs/development/t14-control-verification.md), [real Docker](docs/development/t14-docker-verification.md), [boot streams](docs/development/t14-boot-verification.md); новое StartedAt и отдельный readiness подтверждены до traffic. Actual source/conditional clock projection проверены native k6, clock precision и active-kill completeness не подтверждены. T14 остаётся In Progress, T15 добавляет completeness/hashes; H1/H2 claims запрещены при unknown precision. Канонические требования — HANDOFF/API/algorithms/configurations/metrics.

Config/load resolution:4c5c58e/ecc7eb7, [CI38079651528 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38079651528) по всем3jobs. Прогрев согласован с methodology:30s при α=.3, затем60/150s на initial rate; новый regression suite проверяет0/10/90/180s. Фактический runtime timing и scientific eligibility этим не подтверждаются.

Canonical job resolution:1c6915a, [CI38081064888 success](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/38081064888) по всем3jobs; all468/738 jobs и72CLI/Python/k6 fixtures, matched DAE/no_age, registered E09 source и immutable template/binding проверены. Config содержит initial_states до warmup; Control executor ACK проверен отдельно; adapter integration проверен в pre-traffic functional fixture; полный scientific runtime ещё требуется.
