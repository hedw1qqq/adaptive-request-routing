# ADR 0036 — pure bulk compiler replay

18.10.2026. Scoped senior-architect decision, пункт2 [плана provenance](../architecture/plan-provenance-plan.md). Protocol2/API routing1/HTTP1 не меняются.

19.10.2026 pure API/CLI реализован; [evidence](../development/t15-bulk-compiler-verification.md). Source-bound bridge остаётся следующим prerequisite.

## Решение

`experiment reproduce-batch --inputs <batch-inputs.json> --schedule <batch-schedule.json> --requests <requests.json>` выдаёт full regenerated plan/schedule и resolutions. Requests — array closed объектов block_index/job_index/run_id. Регистрация optional --registration <exact captured file>, с optional --registration-evidence-root <directory>. Для budget оба registration flags запрещены. Для registered обязательна exact original registration; нестандартная selection/inputs независимо проверяются тем же LoadRegistration loader, один раз до pure replay.

Внутренний `ReproduceBatch` повторно проверяет bounded schema/strict JSON snapshot, создаёт PlanOptions из captured plan (registered только через VerifiedRegistration), декодирует exact templates через DecodeConfig, переиспользует NewPreparedBatch. Full regenerated plan и schedule должны совпасть typed value с captured; template/registration/snapshot hashes при этом остаются exact bytes. Requests≤2×selected runs и≤1476, уникальные run IDs, не более2 requests на выбранный job; индексы/run ID валидирует существующий Resolve. Ноль requests допустим для canceled-before-dispatch batch; не придумывать ненаблюдавшиеся runs.

Новый LoadRegistrationWithEvidence(path,evidenceDirectory) использует ту же bounded metadata/hash/relative-path проверку. Explicit evidence root устраняет необходимость копировать bulk pilot raw рядом с временной registration и не меняет Go→Python selection semantics. Legacy LoadRegistration(path) по-прежнему использует directory(path). Загрузка registration — отдельный IO этап; ReproduceBatch без IO и без сетевых/Compose/generator действий.

## Ограничения и risks

Snapshot≤8MiB с LF, schedule/requests≤1MiB каждый, full response≤64MiB. Requests только bounded scalar coordinates/identities, не executable arguments. Ошибки до stdout результата; output source_verified=false/research_results=false/execution_authorized=false. Result не proof происхождения binary, pilot validity, calibration или научный seal. Source bridge в следующем milestone должен проверить committed snapshot/locked compiler, собрать временный executable и проверить его до запуска; raw/proofs до/после и late publication guards обязательны.

## Проверка и приёмка шага

Go budget/default+nondefault registration, fractional template, full plan tamper, schedule/order/budget/hash drift, missing/foreign registration, duplicate/invalid/too many requests, unknown JSON keys; CLI no partial output и external root. Deterministic repeated output и caller immutability. Go tests/vet/build/race, cross-language emitted fixtures. Actual replay из committed code допустим только как functional evidence; compiler provenance gate до bridge не повышается. Документы/Issue/Project обновить, T15 не закрывать.
