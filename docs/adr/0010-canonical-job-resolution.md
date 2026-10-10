# ADR 0010 — canonical jobs и начальные состояния

10.10.2026. Принято для T14 после ADR0009. Следующий шаг соединяет проверенный planner с исполняемой конфигурацией; runtime и scientific eligibility этим не закрываются.

## Контракты и область

Config v1 получает optional `initial_states`: массив `{replica_id, state:{service_multiplier, available, fail_probability}}` в порядке endpoints, ровно по одному элементу на реплику. Отсутствие поля означает прежнее healthy состояние, loader сохраняет его явно. Частичный, пустой, переставленный или повторный список — ошибка. Эти состояния runner применяет и подтверждает **до начала прогрева/нагрузки**, не сбрасывает на t0. Measurement events сохраняют strictly increasing offsets относительно t0. HTTP/admin v1 и библиотека routing не меняются.

`NewJobResolver(PlanOptions, common Config)` сам вызывает BuildPlan и сохраняет immutable template/plan; `Resolve(plan_key, LoadIdentity{RunID,Endpoint})` возвращает независимые значения: arbitrary Job/JSON plan не является trusted input. Registered options получаются только из LoadRegistration. Выход — job, привязка к параметрам плана/registration SHA/E09 source+rates, normalized common-template SHA256, explicit Config, load-plan и проектные offsets. Hash описывает сериализованный normalized common template, не bytes первоначального YAML и не proof калибровки. `research_results=false`, `h2_eligible=false`, unverified prerequisites остаются открытыми в обоих режимах.

Common template — healthy homogeneous deterministic профиль10ms/256 bytes, N4/c4/Q64, IDs replica-1…4 в фиксированном порядке, protocol2 common defaults health/deadlines/SLO/observation/router; выбранная в template политика должна иметь default параметры. Template supplies endpoint origins, CPU work count, профильную C_ref, равные fixed VUs и ресурсы. Scenario/algorithm/seeds/arrivals/events/initial_states заменяются явно canonical job; baseline events должны быть пусты, исходные состояния healthy. Для CPU jobs требуется отдельный CPU template: перенос delay C_ref или guessing iterations запрещён. Настройку policy по template не переносить в main matrix.

Measurement rates считаются round(αC_ref), nearest integer/ties вверх, допустимые1…10^9rps; сохраняются все actual rates. C_ref не перенормируется при fault/mixture. E09 alpha берётся из выбранного Job проверенного Plan, не из defaults resolver. В common template нет доказанного происхождения C_ref/VUs/resources: science gate обязан проверить sealed calibration/freeze позднее, не boolean `verified` от caller.

`job-resolution.schema.json` описывает strict bundle и references к существующим config/load-plan/registration schemas; Go embedding и Python Registry разрешают их офлайн. Wrapper не является manifest результатов. Structural schema и cross-field checks сохраняют обе границы: корректные типы/required keys и согласованность job/config/profile/seeds/duration/E09.

## Canonical mapping

E01 steady .5/300; E02 .2→1.1 ramp420; E03 hold .4×60,1.1×30,.4×210; E04 .5/300 + initial multipliers1,1,2,4; E05a .7/300 replica4×5@60→×1@180; E05b .5/300 replicas3,4 аналогично; E06b .5/300 stop4@60/start4@120; E07 .5/360 initial replica4×5→×1@120; E08 16 alternating .3/.9 holds30s; E09 selected alpha/300; E11 .7/300, .95×5+.05×105ms, E05a faults; E11b .7/300, .95×6+.05×86ms, E05a faults. CPU E01/E05a использует baseline fixed iterations из своего template. E06a/E10 не выдумывать как main cells: они имеют отдельные functional/overhead protocols.

Policies берутся из routing.ConfigFor(job.algorithm,job.variant) и сериализуются полностью с нулевыми коэффициентами. Seeds и observation seed=block+400000 задаются по canonical block. Events deterministic, target replica IDs фиксированы; event IDs stable в пределах run. Повтор получает новый run_id при runtime, policy не получает эти данные.

## Реализация и validation

1. Failing tests: schema/loader initial states, all468/738 jobs, буквальные scenario timelines и смеси, exact matched DAE/no_age, nondefault registered E09 provenance, profile/default/unknown-key rejection, template immutability.
2. Additive schema+Go/Python checks; pure internal/experiment resolver, CLI `resolve-job` с общими plan flags и registry checks (budget fields не разрешены в registered).
3. Cross-validator/pinned k6 fixtures, Go/vet/race/consumer/CI, обновление T14 evidence/Issue/Project.

Риски: перенормировка C_ref→tests shared reference; state at t0 вместо до warmup→явный initial_states контракт; две разные match configs→full-config equality после удаления только variant/β; произвольный plan key→выбор из BuildPlan; утрата registration→binding hash/source tests. Runtime следующий: initialization ACKs, readiness barrier, measured timeline/faults и bounded collection. Формирование config не доказывает фактические faults, точность или validity.
