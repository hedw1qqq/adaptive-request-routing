# T15 — independent integrity E09 references

18.10.2026. Первый bounded шаг [provenance plan](../architecture/plan-provenance-plan.md). Это проверка файлов и hashes, не новое экспериментальное исследование. Source-bound compiler replay ещё не реализован.

## Контракт

`scripts.registration_evidence.audit_registration_references` проверяет selection и каждый declared input относительно explicit registration evidence directory. Safe portable paths, duplicate/case aliases, directories без symlink/reparse, regular leaves, bounded streaming, статусы файла во время и после чтения, final parent/root identities. Scope=referenced_file_integrity_only; observation содержит только relative names/bytes/hashes/missing и inventory SHA, research_results=false. Default registration без references имеет scope=no_external_references. Нет automatic cwd fallback.

Batch audit и seal-batch принимают `--registration-evidence-root <directory>`; examples:

```powershell
.venv/Scripts/python.exe -m scripts.batch_verification audit --input <batch> --registration-evidence-root <registration-directory> --output <fresh-index-outside-evidence>
.venv/Scripts/python.exe -m scripts.canonical_manifest seal-batch --input <batch> --run-id <br_32hex> --registration-evidence-root <registration-directory> --output <fresh-envelope-outside-evidence>
```

Новый gate registration_reference_integrity независим от registration_inputs и plan_provenance. Для нестандартной selection даже корректные hashes не доказывают смысл/качество pilot data; registration_inputs может остаться UNKNOWN. Без root/reference file → UNKNOWN; supplied root без capture, unsafe path/hash/budget contradiction → FAIL. Other batch runs сохраняются. Evidence root не внутри output; output не внутри evidence. На завершении fresh audit и после staging verification/fsync sources перепроверяются; изменение отменяет publication. Нет исполнения reference contents и копирования bulk raw в envelope/Git.

По умолчанию declared files≤10000/aggregate≤1GiB; overrides используют те же hard maxima, что retention. External и batch raw byte budgets независимы; streaming chunk128KiB, каждый metadata document≤64KiB. Защита рассчитана на завершённые immutable evidence, не hostile concurrent writer с восстановлением mtime/inode; общей файловой блокировки нет.

## Evidence

Go export tmp/t15-registration-refs-race-20261018 (Linux focused race) и tmp/t15-registration-refs-go-20261018 (Windows) дополнены **synthetic** registered default/pilot zero-dispatch batches. Cancellation после artifact creation даёт aborted/0runs/две not_started slots; Invoke не вызван, registered cooldown не ожидался, workloads не запускались. Python full plan/schedule/receipt join и external refs проверены cross-OS.

Новые immutable local index outputs: tmp/t15-registration-index-default-20261018 и tmp/t15-registration-index-pilot-20261018, оба storage-only PASS. Pilot refs: synthetic raw.jsonl47bytes + selection.json242bytes, всего289bytes, inventory SHA `2ce8a9937a5ab10bff8f6c5e5baba9c5683ff106487b1d3316a88ab75fc6b3b2`. Registration SHA `7f56013cc712084c470ce6946a20363e0c03d2e991221ce25d020a30c95ad4a2`. Без root — UNKNOWN/registration_evidence_root_not_supplied. Full export file hashes одинаковы до/после; это synthetic metadata, не доказательство фактической pilot calibration. Summary tmp/t15-registration-reference-evidence-20261018.json не tracked.

## Проверки и ограничения

- Python188 tests OK,1skip Windows directory-symlink privilege; hosted Linux выполняет реальный link negative. Focused Windows Go export и Linux race export + independent Python checker PASS. Production Go runtime не менялся.
- Corrupt selection/raw, budgets, traversal/absolute/Windows/aliased paths, missing evidence и legacy capture failure проверены. Исчезновение после чтения классифицируется FAIL (RED→GREEN), не historical missing. Mutation ранее прочитанного reference во время следующего read отклоняется final restat; fresh reviewer независимо подтвердил ValueError вместо stale PASS. Дополнительный late mutation seam после verify_index отменяет publication без изменения исходных export refs (negative uses temporary copy).
- Read-only whole-boundary review: один P2 последовательного чтения устранён, иных конкретных P1/P2 не найдено. Новых claims о точности/ресурсах/научном эффекте нет.
- Предыдущийa39eb13 / CI39147051057 все3 jobs SUCCESS, включая actual batch→canonical seals. CI текущего milestone проверяется отдельно после push. T14/T15 In Progress, main series не запускалась.

Следующий шаг — source-bound compiler replay full plan/schedule/assigned job resolutions на exact captured inputs. Integrity PASS нельзя использовать как замену compiler source proof, pilot validity, precision или freeze.
