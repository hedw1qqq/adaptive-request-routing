# ADR 0014 — replica boot identity и честная полнота физического stream

11.10.2026. Scoped senior-architect plan для O08/T14. Политики, HTTP work/admin state v1, primary H1/H2/H3 и protocol2 не меняются. Описан observation lifecycle; это не решение всей задачи active-kill completeness.

## Контекст и решение

Pool.started — локальный monotonic origin. После Docker start прежнего container ID создаётся новый Pool; смешивание offsets/counters двух Pool даёт ложную временную шкалу. OwnedDocker pin StartedAt защищает от внешней смены процесса, но не идентифицирует raw rows. Текущий writer bounded/nonblocking, terminal-only: SIGKILL может оборвать работу и ненаписанный хвост. Нельзя получить настоящий physical terminal из client/router error или автоматически объявить пропуск ожидаемым censoring.

Каждый Pool получает независимый crypto-random 128-bit boot_id (32 lowercase hex), не связанный с policy/workload/fault seeds. Все новые replica terminal events содержат boot_id и positive terminal_sequence, уникальную внутри этого boot. Sequence назначается до OnTerminal enqueue; наблюдение не меняет policy RNG и не добавляет сетевой IO под workload locks. Concurrent emission может менять порядок строк; анализ сортирует sequence, не предполагает sorted stdout. Не сохраняем бесконечный реестр request IDs в Pool.

Отдельный `replica-lifecycle` schema1 stream содержит boot/shutdown records: run_id, replica_id, boot_id, origin_utc, offset_ns, terminal_count, dropped/write_errors. Boot synchronously пишется до listener/readiness и raw writer goroutine; write failure не позволяет запустить сервер. Shutdown пишется после ServePair→Pool.Close→writer.Close только если Pool и writer завершили drain; при потерях counters сохраняются, закрытие не подтверждает complete=true. /admin/v1/boot возвращает readonly boot identity/origin с нулевым initial terminal_count, а не динамический counter/clock calibration. Endpoint не сообщает policy новую информацию и не меняет existing ACK.

Terminal schema1 получает additive optional boot_id/terminal_sequence совместно (оба либо ни одного). Это позволяет читать исторические synthetic/functional schema1 artifacts; **новые runtime runs обязаны иметь оба** и matching boot record. Legacy rows не получают выдуманный boot ID и запрещены для multi-boot correlation. До main freeze exact commit/schema revision фиксируются в manifest. Raw identifiers не становятся Prometheus labels.

## Полнота и границы вывода

Для закрытого graceful boot проверять startup/shutdown identity, одну запись каждого lifecycle type, одинаковый origin, ordered offsets, zero drops/write errors, unique positive sequence ровно1..terminal_count и отсутствие foreign rows/duplicates. request_id уникален во всём run, в том числе между boots. Sequenced gaps или missing shutdown означают неполный/непроверенный physical stream; отсутствие shutdown даже при отсутствии видимых gaps не доказывает полноту хвоста. Transport-attempt count не равно replica admission count.

При SIGKILL отсутствующие physical terminals **не синтезируются**. Actual client/router outcomes сохраняются полностью, физические service/queue times отсутствующих запросов неизвестны. Tail loss count=null, пока нет независимого admission journal/capture evidence. Stage snapshots/WAL или явное зарегистрированное разделение endpoint eligibility — следующий O08 design; нельзя объявить scientific E06b valid, изменив loss criterion молча. Текущий строгий T15 gate mismatch/loss invalid остаётся. Инженерная forced-kill fixture допустима с physical_complete=false и research_results=false. Эта граница позволяет продолжать runner/T15/analysis без фиктивного прохождения E06b.

## Изменения, риски, проверка

Модули: replica pool/events/http, cmd/replica startup/drain, schema1 replica-event/lifecycle, Python collector/schema checks, real Docker test boot-before/after. Public routing и work-response неизменны. Crypto entropy/initial write failure до Serve; startup write может ждать output pipe, owner ограничивает launch deadline. Lifecycle records и terminal queue writes не должны гоняться за stdout: boot до writer, shutdown после его join. Ошибка ServePair, включая listener bind или HTTP shutdown timeout, закрывает Pool/writer, но запрещает shutdown marker: завершение handlers не подтверждено. Marker completion при штатном закрытии всё равно не означает, что workload был валиден.

Checklist:

1. Tests first: independent Pool boots, terminal identity/sequence under concurrency, readonly boot endpoint; lifecycle closed/graceful and stdout failure tests.
2. Реализовать additive schema/producer, exact stream extraction и boot-to-row correlation; preserve metrics/request counts.
3. Python relational negatives: чужой boot/run/replica, duplicate/gap/count mismatch, missing close/legacy status; unknown tail не zero. Boot restart в real owned Docker fixture; после restart data rows принадлежат новому boot.
4. Focused/all-Go/vet/build/race, Python suites и existing Compose CI; docs/status/tasks/handoff/Issue. O08 closed-bootstrap evidence отделён от active-kill completeness; T14/T15 и precision gates не закрывать преждевременно.
