# ADR0056 — SDK mode в штатных offline readers

Принято24.10.2026. Scoped senior-architect plan: после actual coordinator integration ADR0055 новый receipt должен обрабатываться штатным verifier/retention/runtime readers без fixture-only обхода. Algorithms/HTTP/public routing API/load semantics не меняются.

## Контракты и границы

- Retention принимает два дополнительных **отдельных** receipt kinds только через соответствующую strict schema и полную сверку declared payload hashes. Legacy batch/native/Compose сохраняют прежнее поведение. Clock source не угадывается по наличию файла или marker.
- verify_run выбирает native/Compose и legacy/SDK независимо по зарегистрированному kind + source discriminator. Native имеет точный разрешённый набор14payloads, обязательные completed payloads и отдельные ns source/binding имена. Raw SDK marker/summary/epoch/module/version должны соответствовать сохранённым документам. Mixed modes rejected; counters/drop/gap rules неизменны.
- Captured generator closure проверяется общим auditor: legacy2files, explicit SDK5files. Missing/extra/changed imports rejected, source_verified остаётся false.
- Runtime resource window использует ранее проверенный typed producer binding соответствующего mode, те же conditional lower/upper host offsets и тот же sampling policy. Unknown absolute error не превращается в0, malformed bundle остаётся FAIL.
- SDK reference metadata проверяется как metadata identity, не provenance executable. External SDK dependency не копируется/не исполняется при offline audit и не разрешается через произвольный raw path. Source binding для нового executable пока явно UNKNOWN даже при передаче legacy source evidence. Canonical builder получает unsealed/unknown через существующие gates; полноценная source/retention dependency упаковка и batch registration остаются отдельной работой.

## Риски, проверки, порядок

1. Изменить только readers/retention и source-mode ветвление; сохранить bounded IO, inventory pre/post и all-science=false.
2. Synthetic negatives: wrong/missing source, legacy marker в SDK run, foreign epoch, missing/extra imports, receipt kind/schema mismatch, late hash mutation; native/Compose separation.
3. На уже сохранённых actual SDK native API/CLI/cancel и Compose API/CLI/cancel/fault roots выполнить general verify_run. Drops обязаны дать generator FAIL;4missing physical — events UNKNOWN; abort — execution FAIL; clock/integrity/config остаются независимо проверяемыми.
4. Storage archive/verify/restore одного actual SDK run в новый local path: bytes/identity preserved, source/science gates не повышены. External executable dependency остаётся unresolved source prerequisite.
5. Focused Python и общий suite, default legacy regression, CI; обновить handoff/status/tasks/AC08/AC13. Не повторять clock/module/coordinator scaffolding и не запускать main серию.
