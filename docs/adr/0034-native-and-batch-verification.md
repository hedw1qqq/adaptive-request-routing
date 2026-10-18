# ADR 0034 — native verification и связь batch attempts

18.10.2026. Scoped senior-architect plan T15. API1/protocol2 и Go execution state не меняются.

## Граница и решение

Расширить существующий `scripts.verify_run`, выбирая closed receipt schema по kind, а не по наличию файлов. Native caller-owned endpoints не становятся owned Compose. Проверять сохранённые config/resolution/load, native state-only ограничения, уникальные admin origins, boot identity, control timeline, parsed/raw client equality, workload seed/index, generator summary и conditional clock projection. Сохранить общий bounded reader и inventory до/после; не создавать второй архиватор или executor.

Native `events` означает межкомпонентное reconciliation и остаётся UNKNOWN после успешной проверки client stream: router/physical raw в native receipt отсутствуют. Положительное свидетельство client stream хранится отдельно в observations. Physical/source/runtime/resource/precision/completion gates остаются UNKNOWN с причиной, даже при completed receipt. Переданный Compose source evidence не применяется к native; receipt kind явно входит в report. Неполные/отменённые runs сохраняют исходные failure status, наблюдения и unknowns; повреждённые или противоречивые payload дают FAIL. Boot endpoint доказывает только наблюдавшуюся identity, не shutdown completeness и не отсутствие прежней работы.

## Последующий batch boundary

Общий batch verifier должен читать schedule + append-only ledger, проверять serial assigned→finished/not_attempted, итог attempts, полное повторение block после external_invalid (максимум два), fatal/cancel без автоматического исключения. Каждый dispatch и пропущенный slot остаётся в immutable per-attempt index. Не смешивать методы из разных attempts. Canonical job identity допускается только после join schedule/assignment/retained resolution/receipt hashes; standalone raw не получает выдуманные block/series. Ledger path не используется для произвольного IO: читать только batch-root/runs/run-id; иностранный recorded root допускается явно. Этот этап ещё не считается реализованным по одному native verifier.

## Риски и проверки

- Подмена receipt kind/добавление Compose artifacts: closed native layout и strict schemas; никакого автоматического повышения scope.
- Взаимно согласованные, но неверные config/load: переиспользовать independent ResolveLoad projection.
- Повтор/foreign client, raw mismatch, неверный seed: общий bounded raw parser и event identity.
- Foreign/duplicate boot/admin target, process fault, неверный clock interval: негативные tests с пересчитанными receipt hashes.
- Missing raw при interrupted execution не удалять и не заменять фиктивными событиями.
- Проверить synthetic fixtures, сохранённые реальные native API/CLI/cancel artifacts и hosted fresh native fixture. Проверять неизменность inventory; никаких новых научных результатов.

## Checklist

1. Native receipt dispatch и source scope guard.
2. Native config/control/client/generator/clock audit; независимые unknowns.
3. Negative regression tests, actual immutable fixtures, hosted integration.
4. Обновить status/handoff/Issue T15; T15 остаётся In Progress.
5. Далее общий batch verifier, canonical job join и immutable per-attempt index в той же архитектурной границе.

## Batch implementation plan

`scripts.batch_verification.verify_batch` использует общий inventory/RunReader и verify_run. Closed DTO проверяются по текущим Go structures, ledger — последовательным автоматом; оба разрешённых attempts каждого блока и все job slots входят в индекс, включая не начатые и незавершённые. Root files ограничены receipt/schedule/ledger, retained run directories должны принадлежать assigned IDs. Recorded root задаётся явно при переносе архива; ledger directory никогда не используется для IO.

Canonical job/config/load/plan/template hashes связываются с assignment и сохранённым raw. Опциональный отдельный frozen plan JSON связывает полные ordered groups с schedule; его SHA сохраняется. Этот join подтверждает согласованность идентичности, но сам файл плана не аутентифицирует compiler/registration: plan provenance и scientific eligibility остаются UNKNOWN до отдельной проверки source/freeze prerequisites. Функциональная fixture не получает canonical identity.

`audit_and_publish_batch` создаёт immutable index в новом каталоге вне raw через существующий atomic no-replace publisher; max index64MiB, файловые/байтовые/aggregate event budgets явные. Сохраняются full run reports, input inventory/receipt hashes, claims external_invalid с unverified evidence, fatal/cancel без exclusions и without automatic scientific selection. Повторное чтение index проверяет только storage checksum, не научные claims. При IO/contract/budget failure сохранять структурированный failed report с доступным префиксом, не усекать индекс молча.

Review ruling: batch использует structural inventory(..., verify_receipts=False) с receipt_identity=null, затем валидирует root и каждый child receipt отдельно. Иначе malformed child блокировал остальные reports до ledger parsing. Default archive/restore/seal inventory остаётся strict. Prefix assignments сохраняются также при поздней ledger error. Frozen plan копируется exact bytes; checksum/typed metadata validation не attestation provenance/science.

Проверки: больше одного блока/числа методов; external-invalid→полный repeat; два invalid; cancel до dispatch, внутри run, между runs/summary; missing receipt и orphan directory; изменённые resolution/job/plan/order/limits/hash; foreign IDs/path; публикация/no-overwrite/source mutation; старые actual normal/interrupt и fresh hosted functional fixtures. Новые source/runtime/precision сведения из batch verdict не выводятся.
